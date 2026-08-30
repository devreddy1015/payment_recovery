"""The bounded proposal generator.

Razorpay's PUBLISHED reason-to-remedy mapping is adopted verbatim, and where we
depart from it the departure is labelled as OURS:

  mandate_paused              -> "Ask the customer to resume the mandate & retry"
  mandate_expired / cancelled /
  not_active / debit_instrument_blocked
                              -> "Create a new mandate with the customer"
  insufficient_funds          -> "Ask the customer to add balance to their account
                                  and retry"
  transaction_limit_exceeded  -> "Reach out to the customer to collect the amount."

On the domestic card rail post-exhaustion, `RETRY_DEBIT` is **structurally
unreachable** -- there is no code path here that can emit one -- because Razorpay's
docs say, twice, verbatim: "Manual charging of a domestic card is not supported."
The policy gate would also deny it. Both, deliberately: a gate is not an excuse for a
generator that proposes impossible actions.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from src.agent.tier0.classify import VERSION, Classification
from src.core.config import cal
from src.core.enums import (
    ActionType,
    Channel,
    ChannelSeverity,
    FailureReason,
    MandateState,
    MessageCategory,
    PaymentMethod,
)
from src.core.types import ActionProposal, Customer, EventHistory, FailureEvent, Money

#: Razorpay's own remedy sentences, carried into the proposal so the audit trail
#: shows whose instruction we followed.
REMEDY = {
    FailureReason.INSUFFICIENT_FUNDS:
        "Ask the customer to add balance to their account and retry",
    FailureReason.MANDATE_PAUSED: "Ask the customer to resume the mandate & retry",
    FailureReason.MANDATE_DEAD: "Create a new mandate with the customer",
    FailureReason.INSTRUMENT_BLOCKED: "Create a new mandate with the customer",
    FailureReason.LIMIT_EXCEEDED: "Reach out to the customer to collect the amount.",
    FailureReason.ISSUER_DOWN: "OUR POLICY: suppress while the bank is down",
    FailureReason.PLATFORM_ERROR: "OUR POLICY: retry a Razorpay-side technical error",
    FailureReason.AMBIGUOUS: "OUR POLICY: escalate what the vendor documents as unknowable",
}

#: The rung ladder Arm C climbs, with VOICE removed because it is disabled by config.
_RUNGS = (ChannelSeverity.SMS, ChannelSeverity.WHATSAPP, ChannelSeverity.HUMAN_HANDOFF)
_RUNG_CHANNEL = {
    ChannelSeverity.SMS: Channel.SMS,
    ChannelSeverity.WHATSAPP: Channel.WHATSAPP,
    ChannelSeverity.HUMAN_HANDOFF: Channel.HUMAN,
}


def payday_aligned(at: datetime) -> datetime:
    """Move a retry off the late-month trough and onto the salary-credit window.

    Bounded by `max_defer_days`: without a bound, a failure on the 24th would be
    deferred past the case-open window and silently written off, which would look
    like the scheduler working.
    """
    avoid = set(cal("payday_scheduler.avoid_days_of_month"))
    prefer = set(cal("payday_scheduler.prefer_days_of_month"))
    limit = int(cal("payday_scheduler.max_defer_days"))
    if at.day not in avoid:
        return at
    candidate = at
    for _ in range(limit):
        candidate = candidate + timedelta(days=1)
        if candidate.day in prefer:
            return candidate
    return at


def _contact(event, at, *, action, rung, index, rationale,
             purpose=MessageCategory.SERVICE_INFERRED, reason=None,
             customer_name="") -> ActionProposal:
    """Contacts carry a RENDERED body and the slots it was rendered from.

    Both, deliberately. The body is what the customer sees, so the policy gate has to
    inspect it -- `TCCCPR_PROMO_CONTAMINATION` cannot classify a message it has never
    read. The slots are what grounds it, so I7 can be checked from the audit record
    alone, months later, without re-rendering anything.
    """
    from src.agent.lang.draft import TemplateDrafter
    from src.agent.lang.slots import build_slots

    body, slot_values = None, {}
    if action is not ActionType.HUMAN_HANDOFF and reason is not None:
        slots = build_slots(event, reason, customer_name=customer_name,
                            short_url=f"rzp.io/i/{event.payment_id[-6:]}")
        draft = TemplateDrafter().draft(action, reason, slots)
        body = draft.body
        slot_values = {k: v.value for k, v in slots.items()}

    return ActionProposal(
        event_id=event.event_id, customer_id=event.customer_id, action_type=action,
        scheduled_at=at, amount_paise=event.amount_paise,
        channel=_RUNG_CHANNEL.get(rung, Channel.SMS), severity_rung=rung,
        purpose=purpose, attempt_index=index, method=event.method,
        proposer=VERSION, rationale=rationale, slots=slot_values, body=body)


def _debit(event, at, *, index, rationale) -> ActionProposal:
    return ActionProposal(
        event_id=event.event_id, customer_id=event.customer_id,
        action_type=ActionType.RETRY_DEBIT, scheduled_at=at,
        amount_paise=event.amount_paise, channel=Channel.NONE,
        severity_rung=ChannelSeverity.SILENT_RETRY,
        purpose=MessageCategory.TRANSACTIONAL, attempt_index=index,
        method=event.method, proposer=VERSION, rationale=rationale)


def _next_rung(history: EventHistory, event: FailureEvent, now: datetime) -> ChannelSeverity:
    """Climb one rung, never two, and only once the escalation interval has passed."""
    highest = history.highest_rung
    if highest is None or highest not in _RUNGS:
        return _RUNGS[0]
    gap = timedelta(days=int(cal("tier0.escalate_after_days")))
    last = history.last_contact_at
    if last is not None and now - last < gap:
        return highest
    i = _RUNGS.index(highest)
    return _RUNGS[min(i + 1, len(_RUNGS) - 1)]


def _debit_is_structurally_available(event: FailureEvent, reason: FailureReason) -> bool:
    """The ONE place a RETRY_DEBIT can be authorised into existence.

    A dead mandate and an exhausted domestic card are not merely unwise here, they
    are unreachable: no branch below can construct one. The gate denies them too.
    Both, deliberately -- a gate is not an excuse for a generator that proposes
    actions the platform cannot perform.
    """
    if reason in (FailureReason.MANDATE_DEAD, FailureReason.INSTRUMENT_BLOCKED,
                  FailureReason.LIMIT_EXCEEDED, FailureReason.AMBIGUOUS):
        return False
    if event.mandate_state in (MandateState.EXPIRED, MandateState.CANCELLED,
                               MandateState.NOT_ACTIVE):
        return False
    if event.method is PaymentMethod.CARD_SUBSCRIPTION:
        max_auth = int(cal("platform_behaviour.card_subscription_max_auth_attempts"))
        if event.auth_attempts >= max_auth:
            return False
    limit = 1_500_000
    if event.method in (PaymentMethod.UPI_AUTOPAY, PaymentMethod.CARD_SUBSCRIPTION) \
            and int(event.amount_paise) > limit:
        return False
    return True


def propose(classification: Classification, event: FailureEvent, customer: Customer,
            history: EventHistory, now: datetime) -> list[ActionProposal]:
    reason = classification.reason
    days = (now.date() - event.occurred_at.date()).days
    n_contacts = len(history.contacts_for_event(event.event_id))
    n_debits = history.attempts_for_event(event.event_id)
    remedy = REMEDY[reason]

    # Every workflow terminates. I5 is not a hope.
    if days >= int(cal("tier0.write_off_after_days")):
        return [ActionProposal(
            event_id=event.event_id, customer_id=event.customer_id,
            action_type=ActionType.WRITE_OFF, scheduled_at=now,
            amount_paise=event.amount_paise, channel=Channel.NONE,
            severity_rung=ChannelSeverity.WRITE_OFF,
            purpose=MessageCategory.SERVICE_INFERRED, attempt_index=n_contacts,
            method=event.method, proposer=VERSION,
            rationale=f"no recovery after {days}d; terminal state")]

    if reason is FailureReason.ISSUER_DOWN:
        # Suppress. The gate will also deny it, and the refusal is what gets counted
        # as "contacts we did not send because the bank was down, not the customer".
        return [_contact(event, now, action=ActionType.SEND_MESSAGE,
                         rung=_next_rung(history, event, now), index=n_contacts,
                         rationale=remedy, reason=reason,
                         customer_name=customer.name)]

    if classification.is_ambiguous:
        return [_contact(event, now, action=ActionType.HUMAN_HANDOFF,
                         rung=ChannelSeverity.HUMAN_HANDOFF, index=n_contacts,
                         rationale=remedy, customer_name=customer.name)]

    out: list[ActionProposal] = []

    if reason in (FailureReason.MANDATE_DEAD, FailureReason.INSTRUMENT_BLOCKED):
        out.append(_contact(event, now, action=ActionType.SEND_REAUTH_LINK,
                            rung=_next_rung(history, event, now), index=n_contacts,
                            rationale=remedy, reason=reason,
                            customer_name=customer.name))
        return out

    if reason is FailureReason.LIMIT_EXCEEDED:
        out.append(_contact(event, now, action=ActionType.SEND_PAYMENT_LINK,
                            rung=_next_rung(history, event, now), index=n_contacts,
                            rationale=remedy, reason=reason,
                            customer_name=customer.name))
        return out

    if reason is FailureReason.MANDATE_PAUSED:
        out.append(_contact(event, now, action=ActionType.SEND_MESSAGE,
                            rung=_next_rung(history, event, now), index=n_contacts,
                            rationale=remedy, reason=reason,
                            customer_name=customer.name))

    if _debit_is_structurally_available(event, reason):
        needs_notice = event.method.value in ("upi_autopay", "card_subscription")
        notice_hours = int(cal("platform_behaviour.pre_debit_notice_payment_after_hours"))
        notice_at = history.last_pre_debit_notice_at or event.pre_debit_notice_sent_at
        mature_at = (notice_at + timedelta(hours=24)) if notice_at else None

        if needs_notice and (mature_at is None or mature_at > now):
            if notice_at is None:
                out.append(_contact(
                    event, now, action=ActionType.SEND_PRE_DEBIT_NOTICE,
                    rung=ChannelSeverity.SMS, index=n_contacts,
                    purpose=MessageCategory.SERVICE_INFERRED,
                    rationale="cl.6(a) pre-transaction notification, 24h before the debit",
                    reason=reason, customer_name=customer.name))
            return out

        at = payday_aligned(mature_at if mature_at and mature_at > now else now)
        out.append(_debit(event, at, index=n_debits + 1, rationale=remedy))

    return out
