"""Tier 0: the 4-tuple classifier and the bounded proposal generator.

Coverage is measured against the ambiguous share PRE-REGISTERED in
`config/simulator.yaml` in Session 0, before the classifier existed. That is what
makes it a measurement rather than a dial.
"""

from __future__ import annotations

import pytest

from src.agent.tier0.classify import classify
from src.agent.tier0.propose import payday_aligned, propose
from src.core.config import cal, load_yaml
from src.core.enums import (
    AMBIGUOUS_REASONS,
    ActionType,
    ErrorReason,
    FailureReason,
    MandateState,
    PaymentMethod,
)
from src.core.types import Money
from src.harness.runner import world_for
from tests.factories import DAY0, customer, event, history


# --- the classifier --------------------------------------------------------- #

def test_coverage_is_measured_against_the_pre_registered_ambiguous_share():
    """The ceiling is ~1 - ambiguous_reason_share BY CONSTRUCTION. Landing far above
    it would mean the simulator is making the problem too easy, and the fix would be
    to raise that share -- not to raise the claim."""
    pre_registered = float(load_yaml("simulator.yaml")["ambiguous_reason_share"])
    cases = world_for(7).cases
    ambiguous = sum(1 for c in cases if classify(c.event).is_ambiguous)
    coverage = 1 - ambiguous / len(cases)
    assert coverage <= 1 - pre_registered + 0.04, (
        f"coverage {coverage:.3f} is above the pre-registered ceiling "
        f"{1 - pre_registered:.3f}; the world got easier or the bucket shrank")
    assert coverage >= 1 - pre_registered - 0.05


def test_the_key_is_the_four_tuple_not_the_reason_alone():
    """Razorpay documents source and step enums PER PAYMENT METHOD, so the same
    reason string means different things at different steps. Keying on reason alone
    is the tell of a project that has not read the docs."""
    c = classify(event(error_reason="bank_technical_error", error_source="issuer_bank"))
    assert c.reason is FailureReason.ISSUER_DOWN
    assert c.key == ("upi_autopay", "issuer_bank", "payment_debit_response",
                     "bank_technical_error")
    # Same reason, different source -> different classification.
    d = classify(event(error_reason="bank_technical_error", error_source="razorpay"))
    assert d.reason is FailureReason.PLATFORM_ERROR


def test_out_of_enum_error_source_is_tolerated_not_asserted_on():
    """Razorpay's own netbanking payment.failed sample carries error_source "bank",
    which is not in the documented netbanking source list. A classifier that raises
    on its vendor's own sample payload is brittle with good intentions."""
    c = classify(event(error_source="bank", error_reason="bank_technical_error"))
    assert c.reason is FailureReason.ISSUER_DOWN
    assert c.out_of_enum_source is False        # "bank" IS in our tolerant enum
    d = classify(event(error_source="something_razorpay_added_last_tuesday"))
    assert d.out_of_enum_source is True
    assert d.reason is not None                 # it still classified


def test_the_ambiguous_bucket_is_the_documented_four_and_server_error_is_not_in_it():
    """server_error is documented as "Technical error at Razorpay's server" --
    diagnostic, and it points at Razorpay. Four, not five."""
    assert len(AMBIGUOUS_REASONS) == 4
    for r in AMBIGUOUS_REASONS:
        assert classify(event(error_reason=r.value)).is_ambiguous
        assert classify(event(error_reason=r.value)).vendor_says_unknown
    c = classify(event(error_reason=ErrorReason.SERVER_ERROR.value,
                       error_source="razorpay"))
    assert not c.is_ambiguous and c.reason is FailureReason.PLATFORM_ERROR


def test_a_paused_mandate_is_not_a_dead_one():
    """Razorpay's remedies differ: "Ask the customer to resume the mandate & retry"
    versus "Create a new mandate with the customer". Collapsing them loses a
    recoverable case."""
    assert classify(event(error_reason="mandate_paused",
                          mandate_state=MandateState.PAUSED)).reason \
        is FailureReason.MANDATE_PAUSED
    assert classify(event(error_reason="mandate_expired",
                          mandate_state=MandateState.EXPIRED)).reason \
        is FailureReason.MANDATE_DEAD


def test_an_unmapped_reason_escalates_rather_than_guesses():
    c = classify(event(error_reason="some_new_reason_razorpay_added"))
    assert c.is_ambiguous and not c.vendor_says_unknown


# --- the proposal generator -------------------------------------------------- #

def _propose(ev=None, hist=None, now=DAY0):
    ev = ev or event()
    return propose(classify(ev), ev, customer(), hist or history(now), now)


def test_a_dead_mandate_never_produces_a_retry_debit():
    """Structurally unreachable, not merely denied. The gate would refuse it too --
    both, deliberately: a gate is not an excuse for a generator that proposes
    actions the platform cannot perform."""
    for reason in ("mandate_expired", "mandate_cancelled", "mandate_not_active",
                   "debit_instrument_blocked"):
        ev = event(error_reason=reason, mandate_state=MandateState.EXPIRED)
        actions = {p.action_type for p in _propose(ev)}
        assert ActionType.RETRY_DEBIT not in actions, reason
        assert ActionType.SEND_REAUTH_LINK in actions, (
            'Razorpay\'s documented remedy is "Create a new mandate with the customer"')


def test_a_domestic_card_post_exhaustion_never_produces_a_retry_debit():
    """"Manual charging of a domestic card is not supported." Twice, verbatim."""
    max_auth = int(cal("platform_behaviour.card_subscription_max_auth_attempts"))
    ev = event(method=PaymentMethod.CARD_SUBSCRIPTION, auth_attempts=max_auth)
    h = history(last_pre_debit_notice_at=DAY0.replace(hour=0))
    assert ActionType.RETRY_DEBIT not in {p.action_type for p in _propose(ev, h)}


def test_a_limit_exceeded_event_collects_rather_than_retries():
    """Razorpay: "Reach out to the customer to collect the amount." A retry of the
    same amount will exceed the same limit."""
    ev = event(error_reason="transaction_limit_exceeded")
    actions = {p.action_type for p in _propose(ev)}
    assert actions == {ActionType.SEND_PAYMENT_LINK}


def test_a_paused_mandate_asks_the_customer_to_resume():
    ev = event(error_reason="mandate_paused", mandate_state=MandateState.PAUSED)
    props = _propose(ev)
    assert ActionType.SEND_MESSAGE in {p.action_type for p in props}
    assert any("resume the mandate" in p.rationale for p in props)


def test_insufficient_funds_sends_the_pre_debit_notice_before_the_debit():
    """cl.6(a) needs 24 hours. So the FIRST action on a notice-bearing rail is the
    notice, and the debit is not proposed at all until it has matured."""
    props = _propose()
    assert [p.action_type for p in props] == [ActionType.SEND_PRE_DEBIT_NOTICE]

    from datetime import timedelta
    mature = history(last_pre_debit_notice_at=DAY0 - timedelta(hours=30))
    props = _propose(hist=mature)
    assert ActionType.RETRY_DEBIT in {p.action_type for p in props}


def test_an_ambiguous_event_escalates_to_a_human():
    """Escalating what the vendor documents as unknowable beats a model guessing,
    and the rupee value in that bucket is reported rather than hidden."""
    props = _propose(event(error_reason="payment_failed"))
    assert [p.action_type for p in props] == [ActionType.HUMAN_HANDOFF]


def test_every_workflow_reaches_a_terminal_state():
    from datetime import timedelta
    days = int(cal("tier0.write_off_after_days"))
    ev = event(occurred_at=DAY0 - timedelta(days=days))
    assert [p.action_type for p in _propose(ev)] == [ActionType.WRITE_OFF]


def test_the_payday_scheduler_is_bounded():
    """Without a bound, a failure on the 24th would be deferred past the case-open
    window and silently written off, which would look like the scheduler working."""
    from datetime import datetime, timedelta

    from src.core.types import IST
    limit = int(cal("payday_scheduler.max_defer_days"))
    for day in range(1, 29):
        at = datetime(2026, 9, day, 14, 0, tzinfo=IST)
        moved = payday_aligned(at)
        assert moved >= at
        assert moved - at <= timedelta(days=limit)


def test_the_payday_scheduler_moves_off_the_late_month_trough():
    from datetime import datetime

    from src.core.types import IST
    avoid = set(cal("payday_scheduler.avoid_days_of_month"))
    prefer = set(cal("payday_scheduler.prefer_days_of_month"))
    moved = payday_aligned(datetime(2026, 9, 28, 14, 0, tzinfo=IST))
    assert moved.day in prefer
    assert payday_aligned(datetime(2026, 9, 4, 14, 0, tzinfo=IST)).day == 4
