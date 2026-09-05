"""Builders for policy tests. Deliberately explicit: every default here is a choice
that a test can override, so a test that depends on a value has to say so."""

from __future__ import annotations

from datetime import datetime, timedelta

from src.core.enums import (
    ActionType,
    Channel,
    ChannelSeverity,
    ConsentBasis,
    ContractStatus,
    Intent,
    MandateState,
    MessageCategory,
    PaymentMethod,
    PreferenceStatus,
    Surface,
)
from src.core.types import (
    IST,
    ActionProposal,
    ContactRecord,
    Customer,
    CustomerId,
    DebitRecord,
    EventHistory,
    EventId,
    FailureEvent,
    Money,
    PromiseToPay,
)

CID = CustomerId("cust_0001")
EID = EventId("evt_10427")
DAY0 = datetime(2026, 9, 1, 20, 40, tzinfo=IST)


def customer(**kw) -> Customer:
    base = dict(
        customer_id=CID, name="Priya Sharma",
        consent_basis=ConsentBasis.INFERRED,
        preference_status=PreferenceStatus.UNREGISTERED,
        contract_status=ContractStatus.SUBSISTING,
    )
    return Customer(**{**base, **kw})


def event(**kw) -> FailureEvent:
    base = dict(
        event_id=EID, surface=Surface.MANDATE_DEBIT_FAILURE, customer_id=CID,
        occurred_at=DAY0 - timedelta(days=1), amount_paise=Money(499900),
        method=PaymentMethod.UPI_AUTOPAY, payment_id="pay_10427", order_id="order_10427",
        subscription_id="sub_88213", error_code="BAD_REQUEST_ERROR",
        error_source="customer", error_step="payment_debit_response",
        error_reason="insufficient_funds", mandate_state=MandateState.ACTIVE,
        notification_object_present=True, merchant_name="Vaayu Fitness",
    )
    return FailureEvent(**{**base, **kw})


def proposal(**kw) -> ActionProposal:
    base = dict(
        event_id=EID, customer_id=CID, action_type=ActionType.SEND_MESSAGE,
        scheduled_at=DAY0, amount_paise=Money(499900), channel=Channel.SMS,
        severity_rung=ChannelSeverity.SMS, purpose=MessageCategory.SERVICE_INFERRED,
        attempt_index=0, method=PaymentMethod.UPI_AUTOPAY, proposer="test",
    )
    return ActionProposal(**{**base, **kw})


def debit_proposal(**kw) -> ActionProposal:
    return proposal(**{
        "action_type": ActionType.RETRY_DEBIT, "channel": Channel.NONE,
        "severity_rung": ChannelSeverity.SILENT_RETRY,
        "purpose": MessageCategory.TRANSACTIONAL, **kw})


def history(now: datetime = DAY0, **kw) -> EventHistory:
    return EventHistory(customer_id=CID, now=now, **kw)


def contact(at: datetime, *, channel=Channel.SMS, rung=ChannelSeverity.SMS,
            action=ActionType.SEND_MESSAGE, cost=25,
            category=MessageCategory.SERVICE_INFERRED, event_id=EID) -> ContactRecord:
    return ContactRecord(at=at, event_id=event_id, channel=channel, severity_rung=rung,
                         action_type=action, category=category, cost_paise=Money(cost))


def debit(at: datetime, *, amount=499900, idx=1, outcome=None, event_id=EID) -> DebitRecord:
    from src.core.enums import Outcome
    return DebitRecord(at=at, event_id=event_id, amount_paise=Money(amount),
                       attempt_index=idx, outcome=outcome or Outcome.FAILED)


def notice(hours_before: float, at: datetime = DAY0) -> datetime:
    return at - timedelta(hours=hours_before)


def promise(promised_at: datetime | None = DAY0, **kw) -> PromiseToPay:
    """A dated promise to pay. `promised_at=None` is the "I'll pay soon" case: a
    sentiment, not a commitment, and the rule must treat it as neither."""
    base = dict(
        event_id=EID, customer_id=CID, intent=Intent.PROMISE,
        raw_text="3 tarikh tak kar dunga",
        message_at=DAY0 - timedelta(days=2), promised_at=promised_at,
        confidence=0.91, resolver="explicit_day_of_month",
    )
    return PromiseToPay(**{**base, **kw})
