"""Raw Razorpay webhook envelope -> `FailureEvent`.

`src/sim/envelopes.py` builds byte-shaped Razorpay envelopes and nothing has ever
parsed one back: the simulator hands `FailureEvent` objects straight to the harness.
That left the repo able to *emit* the real shape without being able to *read* it,
which is the half that matters if a stranger wants to point this at their own payload.
This module is the missing half, and it lives here rather than in `src/ui/` because
`src.audit` is inside the I9 firewall's forbidden-import set -- so a parser that
reached for ground truth would fail `tests/arch/test_i9_sim_firewall.py` rather than
pass review.

Three things a real payload does that an invented schema does not:

* the error fields are **flattened onto the payment entity** -- `error_code`,
  `error_description`, `error_source`, `error_step`, `error_reason` -- never nested
  under `error`;
* `amount` is in **paise**, integer, and `50000` means Rs 500;
* `method` is Razorpay's own vocabulary (`upi`, `card`, `netbanking`, `emandate`),
  which is NOT our four-rail split. `upi` is UPI AutoPay only when the payment is
  recurring, and the same string is a one-off collect otherwise.

Out-of-enum values are **tolerated, never asserted on.** Razorpay's own netbanking
sample carries `error_source: "bank"`, which is not in the documented source list for
that method. Everything unmapped is carried through as the raw string and left for
`src.agent.tier0.classify` to route to AMBIGUOUS.

What a webhook genuinely does not carry is not invented here. `auth_attempts`,
`mandate_state` and `notification_object_present` live on the *subscription* entity
and are read only when the delivery `contains` one. `pre_debit_notice_sent_at` is
ours, reconstructed by `project_history` from `audit.jsonl`, and is never guessed
from a payload.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from src.core.enums import MandateState, PaymentMethod, Surface
from src.core.types import IST, CustomerId, EventId, FailureEvent, Money


#: Razorpay sends `created_at` as epoch seconds, which are UTC by definition.
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


class IngestError(ValueError):
    """A payload we will not guess about. Carries the JSON path that was missing, so
    the message is actionable instead of a traceback into a dict lookup."""


#: Razorpay's `method` vocabulary -> our rails, for a payment that IS recurring.
#: `emandate` and `nach` are the same rail to us; RBI/DPSS/2026-27/396 reaches cards,
#: PPI and UPI but NOT NACH/eNACH, and that distinction is enforced in policy, not
#: erased here.
_RECURRING_RAIL = {
    "upi": PaymentMethod.UPI_AUTOPAY,
    "card": PaymentMethod.CARD_SUBSCRIPTION,
    "emandate": PaymentMethod.EMANDATE,
    "nach": PaymentMethod.EMANDATE,
    "netbanking": PaymentMethod.EMANDATE,   # eMandate is netbanking-borne at Razorpay
}
#: Rails on which a failed debit is a MANDATE_DEBIT_FAILURE rather than a plain one.
_MANDATE_RAILS = frozenset({
    PaymentMethod.UPI_AUTOPAY, PaymentMethod.CARD_SUBSCRIPTION, PaymentMethod.EMANDATE,
})


def _entity(env: Mapping[str, Any], name: str) -> Mapping[str, Any] | None:
    node = env.get("payload", {}).get(name, {})
    ent = node.get("entity") if isinstance(node, Mapping) else None
    return ent if isinstance(ent, Mapping) else None


def _paise(raw: Any) -> Money:
    """Money is an int in paise. A float amount is a bug upstream, not a value to
    round: `1499.5` paise does not exist, and silently truncating it is how a
    reconciliation breaks three months later."""
    if isinstance(raw, bool) or raw is None:
        raise IngestError("payload.payment.entity.amount is missing")
    if isinstance(raw, float) and not raw.is_integer():
        raise IngestError(f"amount {raw!r} is fractional; paise are integers")
    try:
        return Money(int(raw))
    except (TypeError, ValueError):
        raise IngestError(f"amount {raw!r} is not an integer number of paise") from None


def _when(raw: Any, *, path: str) -> datetime:
    """Razorpay sends `created_at` as epoch SECONDS. An ISO string is accepted too,
    because that is what a hand-written test case will reach for."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        # Epoch arithmetic, NOT `datetime.fromtimestamp`. Even with an explicit tz,
        # `fromtimestamp` is on the banned list in `tests/arch/test_no_wall_clock.py`
        # alongside `now` and `today`, because its no-tz form silently reads the
        # host's local zone -- an ambient dependency in a repo whose headline claim is
        # determinism. Adding an exemption for the safe spelling would weaken the AST
        # test for every future caller; this spelling needs no exemption.
        return (_EPOCH + timedelta(seconds=int(raw))).astimezone(IST)
    if isinstance(raw, str):
        try:
            return datetime.fromisoformat(raw).astimezone(IST)
        except ValueError:
            raise IngestError(f"{path} {raw!r} is neither epoch seconds nor ISO-8601") from None
    raise IngestError(f"{path} is missing")


def rail_of(method_raw: str, *, recurring: bool) -> PaymentMethod:
    """Razorpay's `method` is not our rail, and the difference is load-bearing: `upi`
    is UPI AutoPay when the payment is recurring and a one-off collect when it is not,
    and Arm B does something completely different on each.

    Our own four values are accepted verbatim, because `src/sim/envelopes.py` writes
    `method.value` into the envelope it builds and a parser that could not read its
    own emitter would be a parser nobody had run end to end.
    """
    raw = (method_raw or "").strip().lower()
    try:
        return PaymentMethod(raw)
    except ValueError:
        pass
    if recurring and raw in _RECURRING_RAIL:
        return _RECURRING_RAIL[raw]
    # Not recurring, or a method we do not map (wallet, emi, paylater). A one-off
    # collection is the PAYMENT_LINK rail, which is the honest place for it: it is the
    # rail whose incumbent behaviour is "reminders, no platform retry".
    return PaymentMethod.PAYMENT_LINK


def parse_payment_failed(body: bytes | str | Mapping[str, Any]) -> FailureEvent:
    """The `payment.failed` envelope, as Razorpay actually sends it.

    `bytes` is the preferred input and is what `src.audit.webhook.verify` signs over:
    Razorpay's docs say, in those words, *"Do not parse or cast the webhook request
    body"*, so the raw body is what a caller should be holding.
    """
    if isinstance(body, (bytes, bytearray)):
        body = body.decode("utf-8")
    if isinstance(body, str):
        try:
            env = json.loads(body)
        except json.JSONDecodeError as exc:
            raise IngestError(f"body is not JSON: {exc}") from None
    else:
        env = body
    if not isinstance(env, Mapping):
        raise IngestError("body is not a JSON object")

    name = env.get("event", "")
    if name and name != "payment.failed":
        raise IngestError(
            f"event is {name!r}; `recovery try` reads payment.failed. "
            "Subscription and invoice surfaces reach the agent through the harness.")

    pay = _entity(env, "payment")
    if pay is None:
        raise IngestError("payload.payment.entity is missing")

    currency = pay.get("currency", "INR")
    if currency != "INR":
        raise IngestError(f"currency is {currency!r}; this system is INR-only by design")

    sub = _entity(env, "subscription") or {}
    subscription_id = pay.get("subscription_id") or sub.get("id")
    invoice_id = pay.get("invoice_id")
    recurring = bool(
        subscription_id or invoice_id
        or pay.get("recurring") in (True, "1", 1, "preferred", "auto")
        or pay.get("token_id"))
    rail = rail_of(str(pay.get("method", "")), recurring=recurring)

    occurred_at = _when(pay.get("created_at", env.get("created_at")),
                        path="payload.payment.entity.created_at")

    notes = pay.get("notes") if isinstance(pay.get("notes"), Mapping) else {}

    # A webhook carries no customer_id of ours on most flows. Razorpay's own
    # `customer_id` is used when present; otherwise the payment id IS the stable
    # identity for this event and pretending otherwise would invent a join key.
    customer_id = (pay.get("customer_id") or notes.get("customer_id")
                   or f"cust_of_{pay.get('id', 'unknown')}")

    mandate_state = MandateState.NONE
    raw_state = sub.get("status") or pay.get("mandate_state")
    if raw_state:
        try:
            mandate_state = MandateState(str(raw_state).lower())
        except ValueError:
            # `halted`, `pending`, `authenticated`... Razorpay's subscription status
            # vocabulary is larger than our mandate vocabulary. Unmapped is NONE, and
            # the classifier routes on the reason instead.
            mandate_state = MandateState.NONE
    elif rail in _MANDATE_RAILS:
        mandate_state = MandateState.ACTIVE

    return FailureEvent(
        event_id=EventId(str(env.get("id") or pay.get("id") or "evt_unknown")),
        surface=(Surface.MANDATE_DEBIT_FAILURE if rail in _MANDATE_RAILS
                 else Surface.PAYMENT_FAILURE),
        customer_id=CustomerId(str(customer_id)),
        occurred_at=occurred_at,
        amount_paise=_paise(pay.get("amount")),
        method=rail,
        payment_id=str(pay.get("id", "")),
        order_id=str(pay.get("order_id") or ""),
        subscription_id=str(subscription_id) if subscription_id else None,
        invoice_id=str(invoice_id) if invoice_id else None,
        error_code=str(pay.get("error_code") or ""),
        error_description=str(pay.get("error_description") or ""),
        # str, NOT the enum: Razorpay's own netbanking sample carries "bank".
        error_source=str(pay.get("error_source") or "unknown"),
        error_step=str(pay.get("error_step") or "unknown"),
        error_reason=str(pay.get("error_reason") or "payment_failed"),
        auth_attempts=int(sub.get("auth_attempts", 0) or 0),
        mandate_state=mandate_state,
        # UPI AutoPay: a notification object on the order means Razorpay does NOT
        # retry. It is a fact about the order, so it is only true when we are told.
        notification_object_present=bool(
            sub.get("notification_object_present",
                    pay.get("notification_object_present", False))),
        # NEVER guessed from a payload: this is ours, folded out of audit.jsonl.
        pre_debit_notice_sent_at=None,
        merchant_name=str(notes.get("merchant_name") or pay.get("description") or ""),
        instrument={k: str(v) for k, v in pay.items()
                    if k in ("bank", "vpa", "wallet", "card_type", "network") and v},
    )
