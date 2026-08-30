"""`src/audit/ingest.py` -- the Razorpay envelope, read back.

The repo could always EMIT a byte-shaped `payment.failed` (`src/sim/envelopes.py`)
and could never READ one: the simulator hands `FailureEvent` objects straight to the
harness, so the envelope was written and never parsed. These tests close that loop in
the only way that means anything -- by parsing the emitter's own output and checking
the fields survive -- and then pin the three places a hand-rolled parser gets a real
payload wrong.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src.audit.ingest import IngestError, parse_payment_failed, rail_of
from src.core.enums import MandateState, PaymentMethod, Surface
from src.core.types import IST
from src.sim.envelopes import OUT_OF_ENUM_SOURCE, REASON_ENVELOPE

AT = datetime(2026, 8, 31, 12, 10, tzinfo=IST)


def _emit(reason, method=PaymentMethod.UPI_AUTOPAY, **kw):
    """Built by the SIMULATOR's emitter, parsed by the AGENT's reader. Importing both
    is fine here -- I9 forbids the edge inside `src/`, and this test exists precisely
    to prove the two halves agree without either importing the other."""
    from src.sim.envelopes import payment_failed
    er, es, est, code, desc = REASON_ENVELOPE[reason]
    body = dict(payment_id="pay_rt01", order_id="order_rt01", amount_paise=308100,
                method=method, error_code=code, error_description=desc,
                error_source=es, error_step=est, error_reason=er, created_at=AT,
                subscription_id="sub_rt01")
    body.update(kw)
    return payment_failed(**body)


@pytest.mark.parametrize("reason", list(REASON_ENVELOPE))
def test_every_emitted_envelope_parses_back_to_the_same_fields(reason):
    env = _emit(reason)
    ent = env["payload"]["payment"]["entity"]
    event = parse_payment_failed(env)
    assert event.payment_id == ent["id"]
    assert int(event.amount_paise) == ent["amount"]
    assert event.error_code == ent["error_code"]
    assert event.error_source == ent["error_source"]
    assert event.error_step == ent["error_step"]
    assert event.error_reason == ent["error_reason"]
    assert event.occurred_at == AT
    assert event.method is PaymentMethod.UPI_AUTOPAY


def test_bytes_are_accepted_because_bytes_are_what_the_signature_covers():
    """Razorpay's docs, in those words: "Do not parse or cast the webhook request
    body." A caller holding the raw body must be able to hand it straight over."""
    import json
    env = _emit(next(iter(REASON_ENVELOPE)))
    raw = json.dumps(env).encode()
    assert parse_payment_failed(raw) == parse_payment_failed(env)


# -- the three things a hand-rolled parser gets wrong ------------------------- #

def test_method_is_not_the_rail_and_recurrence_is_what_separates_them():
    """`upi` is UPI AutoPay when the payment recurs and a one-off collect when it
    does not, and Arm B does something completely different on each. A parser that
    mapped the string alone would silently file every UPI collect on the AutoPay rail
    and inherit its debit windows."""
    assert rail_of("upi", recurring=True) is PaymentMethod.UPI_AUTOPAY
    assert rail_of("upi", recurring=False) is PaymentMethod.PAYMENT_LINK
    assert rail_of("card", recurring=True) is PaymentMethod.CARD_SUBSCRIPTION
    assert rail_of("card", recurring=False) is PaymentMethod.PAYMENT_LINK
    # Our own four values round-trip, because the emitter writes `method.value`.
    for m in PaymentMethod:
        assert rail_of(m.value, recurring=True) is m


def test_a_subscription_id_alone_makes_a_payment_recurring():
    env = _emit(next(iter(REASON_ENVELOPE)))
    env["payload"]["payment"]["entity"]["method"] = "upi"
    assert parse_payment_failed(env).method is PaymentMethod.UPI_AUTOPAY
    del env["payload"]["payment"]["entity"]["subscription_id"]
    assert parse_payment_failed(env).method is PaymentMethod.PAYMENT_LINK


def test_the_out_of_enum_source_razorpay_itself_sends_is_carried_through():
    """Razorpay's own netbanking sample carries `error_source: "bank"`, which is not
    in the documented source list for that method. Asserting on it would reject the
    vendor's own payload."""
    env = _emit(next(iter(REASON_ENVELOPE)))
    env["payload"]["payment"]["entity"]["error_source"] = OUT_OF_ENUM_SOURCE
    assert parse_payment_failed(env).error_source == OUT_OF_ENUM_SOURCE


def test_amount_stays_an_integer_number_of_paise():
    env = _emit(next(iter(REASON_ENVELOPE)))
    env["payload"]["payment"]["entity"]["amount"] = 50000
    assert int(parse_payment_failed(env).amount_paise) == 50000     # Rs 500
    env["payload"]["payment"]["entity"]["amount"] = 1499.5
    with pytest.raises(IngestError, match="fractional"):
        parse_payment_failed(env)


# -- what it refuses to guess about ------------------------------------------ #

def test_a_non_inr_payload_is_refused_rather_than_converted():
    env = _emit(next(iter(REASON_ENVELOPE)))
    env["payload"]["payment"]["entity"]["currency"] = "USD"
    with pytest.raises(IngestError, match="INR-only"):
        parse_payment_failed(env)


def test_a_different_event_type_is_refused_by_name():
    env = _emit(next(iter(REASON_ENVELOPE)))
    env["event"] = "payment.captured"
    with pytest.raises(IngestError, match="payment.captured"):
        parse_payment_failed(env)


def test_the_pre_debit_notice_is_never_read_off_a_payload():
    """It is OUR record, folded out of audit.jsonl by `project_history`. A payload
    that claimed one would be a merchant asserting its own cl.6(a) compliance, and
    believing it would make I4 unfalsifiable."""
    env = _emit(next(iter(REASON_ENVELOPE)))
    env["payload"]["payment"]["entity"]["pre_debit_notice_sent_at"] = \
        (AT - timedelta(hours=48)).isoformat()
    assert parse_payment_failed(env).pre_debit_notice_sent_at is None


def test_a_mandate_rail_gets_the_mandate_surface():
    env = _emit(next(iter(REASON_ENVELOPE)))
    assert parse_payment_failed(env).surface is Surface.MANDATE_DEBIT_FAILURE
    # Razorpay's own vocabulary, with nothing recurring about it. Note the emitter
    # writes OUR value (`upi_autopay`), which names the rail outright and therefore
    # outranks the recurrence sniff -- so the string has to be put back to `upi` for
    # this to be a question at all.
    env["payload"]["payment"]["entity"]["method"] = "upi"
    del env["payload"]["payment"]["entity"]["subscription_id"]
    assert parse_payment_failed(env).surface is Surface.PAYMENT_FAILURE


def test_an_unmapped_subscription_status_is_none_not_a_guess():
    """Razorpay's subscription vocabulary (`halted`, `authenticated`, `pending`) is
    larger than our mandate vocabulary. Mapping `halted` onto `cancelled` would invent
    a terminal state and I4 would then refuse a debit that is actually available."""
    env = _emit(next(iter(REASON_ENVELOPE)))
    env["payload"]["subscription"] = {"entity": {"id": "sub_rt01", "status": "halted",
                                                 "auth_attempts": 4}}
    event = parse_payment_failed(env)
    assert event.mandate_state is MandateState.NONE
    assert event.auth_attempts == 4          # read off the entity, never counted here


def test_garbage_gets_a_message_and_not_a_traceback():
    with pytest.raises(IngestError, match="not JSON"):
        parse_payment_failed(b"{definitely not json")
    with pytest.raises(IngestError, match="payload.payment.entity"):
        parse_payment_failed({"event": "payment.failed", "payload": {}})
