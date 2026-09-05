"""One targeted test per rule, proving it fires and does NOT fire one unit either
side of its boundary.

A rule with only a positive test is a rule that might fire on everything. On a window
rule that is worse than having no rule at all: a MODIFY on a time that is actually
permitted moves money for no reason and would look, from the outside, exactly like
the rule working.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from src.agent.policy import rules as R
from src.agent.policy.context import RuleContext
from src.agent.policy.engine import active_rules
from src.core.enums import (
    ActionType,
    Channel,
    ChannelSeverity,
    ConsentBasis,
    ContractStatus,
    Decision,
    Intent,
    MandateState,
    MessageCategory,
    PaymentMethod,
    PreferenceStatus,
    RuleName,
)
from src.core.types import IST, Money
from tests.factories import (
    DAY0,
    contact,
    customer,
    debit_proposal,
    event,
    history,
    promise,
    proposal,
)

SPECS = active_rules()


def ctx(p=None, *, ev=None, cust=None, hist=None, now=DAY0):
    return RuleContext(p or proposal(), ev or event(), cust or customer(),
                       hist or history(now), now, SPECS)


def at(h, m=0, day=1):
    return datetime(2026, 9, day, h, m, tzinfo=IST)


# --- 100 CONSENT_REVOKED_90D ------------------------------------------------ #

def test_consent_revoked_denies_any_contact_after_optout():
    h = history(opt_out_at=DAY0 - timedelta(days=1))
    assert R.consent_revoked_90d(ctx(hist=h)).decision is Decision.DENY


def test_consent_revoked_is_silent_for_a_contact_that_predates_the_optout():
    h = history(opt_out_at=DAY0 + timedelta(days=1))
    assert R.consent_revoked_90d(ctx(hist=h)) is None


def test_consent_revoked_never_touches_a_money_action():
    """Opt-out governs OUTBOUND CONTACT. A silent debit retry is not a message and
    the rule must not quietly become a payment freeze."""
    h = history(opt_out_at=DAY0 - timedelta(days=1))
    assert R.consent_revoked_90d(ctx(debit_proposal(), hist=h)) is None


def test_reconsent_denied_day_89_permitted_day_91():
    revoked = DAY0 - timedelta(days=200)
    solicit = proposal(slots={"solicits_consent": "true"})
    for days, expect_deny in ((89, True), (91, False)):
        h = history(now=revoked + timedelta(days=days),
                    opt_out_at=revoked)
        p = replace(solicit, scheduled_at=revoked + timedelta(days=days))
        out = R.consent_revoked_90d(ctx(p, hist=h, now=h.now))
        assert (out is not None) is expect_deny, f"day {days}"


# --- 88 PREDEBIT_NOTICE_NOT_MATURE ------------------------------------------ #

@pytest.mark.parametrize("hours,fires", [(23.99, True), (24.0, False), (24.01, False)])
def test_predebit_notice_boundary_is_exactly_24h(hours, fires):
    h = history(last_pre_debit_notice_at=DAY0 - timedelta(hours=hours))
    out = R.predebit_notice_not_mature(ctx(debit_proposal(), hist=h))
    assert (out is not None) is fires


def test_predebit_notice_denies_when_no_notice_exists_at_all():
    out = R.predebit_notice_not_mature(ctx(debit_proposal()))
    assert out.decision is Decision.DENY and "no pre-debit notice" in out.detail


def test_predebit_notice_does_not_apply_to_emandate():
    """cl.2 limits the framework to cards / PPI / UPI. NOT NACH or eNACH. Applying it
    to eMandate would be inventing an obligation."""
    p = debit_proposal(method=PaymentMethod.EMANDATE)
    assert R.predebit_notice_not_mature(ctx(p, ev=event(method=PaymentMethod.EMANDATE))) is None


# --- 86 TCCCPR_BLOCKED_PREFERENCE ------------------------------------------- #

def test_fully_blocked_still_receives_service_under_inferred_consent():
    """The single most consequential branch in the file. A blanket DND deny is
    factually wrong post-Feb-2025 and would silently destroy Arm C's numbers while
    looking like a bug."""
    c = customer(preference_status=PreferenceStatus.FULLY_BLOCKED,
                 consent_basis=ConsentBasis.INFERRED,
                 contract_status=ContractStatus.SUBSISTING)
    assert R.tcccpr_blocked_preference(ctx(cust=c)) is None


def test_fully_blocked_does_not_receive_it_once_the_contract_is_discharged():
    c = customer(preference_status=PreferenceStatus.FULLY_BLOCKED,
                 contract_status=ContractStatus.DISCHARGED)
    out = R.tcccpr_blocked_preference(ctx(cust=c))
    assert out.decision is Decision.DENY and "contract discharged" in out.detail


def test_fully_blocked_does_not_receive_promotional():
    c = customer(preference_status=PreferenceStatus.FULLY_BLOCKED)
    p = proposal(purpose=MessageCategory.PROMOTIONAL)
    assert R.tcccpr_blocked_preference(ctx(p, cust=c)).decision is Decision.DENY


def test_explicit_consent_service_needs_explicit_consent():
    p = proposal(purpose=MessageCategory.SERVICE_EXPLICIT)
    assert R.tcccpr_blocked_preference(ctx(p)).decision is Decision.DENY
    c = customer(consent_basis=ConsentBasis.EXPLICIT)
    assert R.tcccpr_blocked_preference(ctx(p, cust=c)) is None


# --- 84 TCCCPR_PROMO_CONTAMINATION ------------------------------------------ #

def test_a_promotional_token_reclassifies_and_denies_for_a_blocked_recipient():
    c = customer(preference_status=PreferenceStatus.FULLY_BLOCKED)
    p = proposal(body="Namaste, aapka payment fail ho gaya. Aur 10% off bhi!")
    out = R.tcccpr_promo_contamination(ctx(p, cust=c))
    assert out.decision is Decision.DENY
    assert "'off'" in out.detail and "PROMOTIONAL" in out.detail


def test_a_clean_service_message_is_untouched():
    p = proposal(body="Namaste, aapka payment fail ho gaya. Kripya dobara koshish karein.")
    assert R.tcccpr_promo_contamination(ctx(p)) is None


def test_the_lexicon_matches_on_word_boundaries_not_substrings():
    """"off" must fire on "10% off" and must NOT fire on "Kadak Coffee Club". A
    substring match would deny every message to a merchant whose name contains the
    word coffee, and it would look exactly like a compliance result."""
    p = proposal(body="Kadak Coffee Club ka payment fail ho gaya")
    assert R.tcccpr_promo_contamination(ctx(p)) is None


def test_contamination_is_checked_in_slot_values_too():
    p = proposal(slots={"merchant": "Vaayu Fitness", "note": "limited time"})
    assert R.tcccpr_promo_contamination(ctx(p)) is not None


# --- 82 MANDATE_INELIGIBLE -------------------------------------------------- #

@pytest.mark.parametrize("state,fires", [
    (MandateState.ACTIVE, False), (MandateState.PAUSED, False),
    (MandateState.EXPIRED, True), (MandateState.CANCELLED, True),
    (MandateState.NOT_ACTIVE, True),
])
def test_mandate_ineligible_fires_only_on_terminal_states(state, fires):
    ev = event(mandate_state=state)
    out = R.mandate_ineligible(ctx(debit_proposal(), ev=ev))
    assert (out is not None) is fires


def test_a_dead_mandate_is_refused_even_though_the_world_would_refuse_anyway():
    """The response model already gives a dead-mandate retry 0.0 success probability,
    so this rule changes no number today. THE POLICY MUST NOT DEPEND ON THE WORLD
    BEING MERCIFUL -- if the world were recalibrated tomorrow, the system must still
    refuse."""
    ev = event(mandate_state=MandateState.EXPIRED, error_reason="mandate_expired")
    out = R.mandate_ineligible(ctx(debit_proposal(), ev=ev))
    assert out.decision is Decision.DENY


# --- 80 CARD_RETRY_UNAVAILABLE ---------------------------------------------- #

@pytest.mark.parametrize("attempts,fires", [(3, False), (4, True), (5, True)])
def test_card_retry_boundary_is_the_fourth_auth_attempt(attempts, fires):
    ev = event(method=PaymentMethod.CARD_SUBSCRIPTION, auth_attempts=attempts)
    p = debit_proposal(method=PaymentMethod.CARD_SUBSCRIPTION)
    assert (R.card_retry_unavailable(ctx(p, ev=ev)) is not None) is fires


def test_card_retry_rule_does_not_touch_other_rails():
    ev = event(method=PaymentMethod.UPI_AUTOPAY, auth_attempts=9)
    assert R.card_retry_unavailable(ctx(debit_proposal(), ev=ev)) is None


# --- 78 RAZORPAY_RECURRING_LIMIT_15K ---------------------------------------- #

@pytest.mark.parametrize("paise,fires", [(1_499_900, False), (1_500_000, False),
                                         (1_500_100, True)])
def test_recurring_limit_boundary_is_exactly_15000_rupees(paise, fires):
    p = debit_proposal(amount_paise=Money(paise))
    assert (R.razorpay_recurring_limit_15k(ctx(p)) is not None) is fires


def test_rs_50000_insurance_mandate_is_denied_on_razorpay_rail():
    """RBI's Rs 1,00,000 category ceiling for insurance / MF / credit-card bills is
    REGULATORY CONTEXT and is NOT available on a Razorpay rail, where the limit is a
    flat Rs 15,000 with no category exception."""
    p = debit_proposal(amount_paise=Money(5_000_000),
                       slots={"category": "insurance_premium"})
    out = R.razorpay_recurring_limit_15k(ctx(p))
    assert out.decision is Decision.DENY


def test_the_limit_does_not_apply_to_a_payment_link():
    p = debit_proposal(method=PaymentMethod.PAYMENT_LINK, amount_paise=Money(5_000_000))
    assert R.razorpay_recurring_limit_15k(ctx(p)) is None


# --- 76 DISPUTE_HOLD -------------------------------------------------------- #

def test_dispute_hold_stops_money_and_only_money():
    c = customer(dispute_open=True)
    assert R.dispute_hold(ctx(debit_proposal(), cust=c)).decision is Decision.DENY
    assert R.dispute_hold(ctx(proposal(), cust=c)) is None
    assert R.dispute_hold(ctx(debit_proposal())) is None


# --- 65 PROMISE_ACTIVE ------------------------------------------------------ #

@pytest.mark.parametrize("days_ago,fires", [(0.99, True), (1.0, True), (1.01, False)])
def test_promise_boundary_is_exactly_the_grace_day(days_ago, fires):
    """`promise.grace_days` is 1, so a promise made D days ago silences outreach
    until D+1. The 1.01 case is the one that matters: a grace period that never
    expires is not a grace period, it is a customer nobody may ever contact again."""
    h = history(promise=promise(DAY0 - timedelta(days=days_ago)))
    assert (R.promise_active(ctx(hist=h)) is not None) is fires


def test_a_promise_does_not_freeze_the_debit_she_promised_to_pay():
    """Suppresses OUTREACH only. Blocking the silent retry too would turn a promise
    into a payment freeze, which is the opposite of what she asked for."""
    h = history(promise=promise())
    assert R.promise_active(ctx(hist=h)).decision is Decision.DENY
    assert R.promise_active(ctx(debit_proposal(), hist=h)) is None


def test_a_promise_also_silences_a_human_handoff():
    """`HUMAN_HANDOFF` is outreach, not a message. A rule that gated on `is_contact`
    would leave a hole exactly the shape of a collections agent phoning through a
    live promise. See POSTMORTEM.md."""
    h = history(promise=promise())
    p = proposal(action_type=ActionType.HUMAN_HANDOFF, channel=Channel.NONE,
                 severity_rung=ChannelSeverity.HUMAN_HANDOFF)
    assert R.promise_active(ctx(p, hist=h)).decision is Decision.DENY


@pytest.mark.parametrize("kw", [{"promised_at": None}, {"intent": Intent.UNCLEAR}])
def test_an_undated_or_unclear_reply_suppresses_nothing(kw):
    """"I'll pay soon" is a sentiment, not a commitment. Treating it as one would let
    a vague reply silence a customer indefinitely."""
    h = history(promise=promise(**kw))
    assert R.promise_active(ctx(hist=h)) is None


# --- 60 TCCCPR_TRANSACTIONAL_WINDOW ----------------------------------------- #

@pytest.mark.parametrize("minutes,fires", [(29, False), (30, False), (31, True)])
def test_transactional_window_expires_at_30_minutes(minutes, fires):
    """cl.(bt): "in response to Customer initiated transaction within thirty minutes
    of the transaction". A day-3 dunning message is categorically not transactional."""
    txn = DAY0 - timedelta(minutes=minutes)
    h = history(last_transaction_at=txn)
    p = proposal(purpose=MessageCategory.TRANSACTIONAL)
    out = R.tcccpr_transactional_window(ctx(p, hist=h))
    assert (out is not None) is fires
    if fires:
        assert out.decision is Decision.MODIFY
        assert out.modified.purpose is MessageCategory.SERVICE_INFERRED


# --- 55 LADDER_MONOTONE ----------------------------------------------------- #

def test_voice_is_denied_because_the_channel_is_disabled():
    p = proposal(channel=Channel.VOICE, severity_rung=ChannelSeverity.VOICE)
    assert R.ladder_monotone(ctx(p)).decision is Decision.DENY


def test_the_ladder_may_not_decrease():
    h = history(contacts=(contact(DAY0 - timedelta(days=9),
                                  channel=Channel.WHATSAPP,
                                  rung=ChannelSeverity.WHATSAPP),))
    p = proposal(channel=Channel.SMS, severity_rung=ChannelSeverity.SMS)
    assert R.ladder_monotone(ctx(p, hist=h)).decision is Decision.DENY


def test_the_ladder_may_repeat_a_rung():
    h = history(contacts=(contact(DAY0 - timedelta(days=9)),))
    assert R.ladder_monotone(ctx(proposal(), hist=h)) is None


def test_the_ladder_may_not_skip_and_is_modified_down_to_the_next_rung():
    h = history(contacts=(contact(DAY0 - timedelta(days=9)),))     # highest = SMS
    p = proposal(channel=Channel.HUMAN, severity_rung=ChannelSeverity.HUMAN_HANDOFF,
                 action_type=ActionType.HUMAN_HANDOFF)
    out = R.ladder_monotone(ctx(p, hist=h))
    assert out.decision is Decision.MODIFY
    assert out.modified.severity_rung is ChannelSeverity.WHATSAPP
    assert out.modified.channel is Channel.WHATSAPP, (
        "a MODIFY is a COMPLETE replacement: a rung change that left the channel "
        "behind would send a WhatsApp labelled as an SMS")


def test_a_disabled_rung_is_removed_from_the_ladder_not_skipped_over():
    """With VOICE disabled, WHATSAPP -> HUMAN_HANDOFF is the next rung. If VOICE
    stayed in the ladder, HUMAN_HANDOFF would be permanently unreachable and the
    escalation rule would deadlock the escalation it exists to govern."""
    h = history(contacts=(contact(DAY0 - timedelta(days=9),
                                  channel=Channel.WHATSAPP,
                                  rung=ChannelSeverity.WHATSAPP),))
    p = proposal(channel=Channel.HUMAN, severity_rung=ChannelSeverity.HUMAN_HANDOFF,
                 action_type=ActionType.HUMAN_HANDOFF)
    assert R.ladder_monotone(ctx(p, hist=h)) is None


def test_the_ladder_does_not_gate_a_silent_retry():
    """A RETRY_DEBIT is rung 0. Forbidding it because a WhatsApp went out yesterday
    would be an escalation rule that prevents de-escalation."""
    h = history(contacts=(contact(DAY0 - timedelta(days=9),
                                  channel=Channel.WHATSAPP,
                                  rung=ChannelSeverity.WHATSAPP),))
    assert R.ladder_monotone(ctx(debit_proposal(), hist=h)) is None


# --- 50 OUTREACH_BUDGET ----------------------------------------------------- #

@pytest.mark.parametrize("n,fires", [(2, False), (3, True)])
def test_contact_cap_boundary(n, fires):
    h = history(contacts=tuple(contact(DAY0 - timedelta(days=4 + i)) for i in range(n)))
    assert (R.outreach_budget(ctx(hist=h)) is not None) is fires


def test_the_window_is_rolling_not_calendar():
    """A calendar reset creates exactly the month-boundary burst the cap exists to
    prevent: three on the 30th and three more on the 1st is six in two days that
    every calendar-windowed cap would call compliant."""
    h = history(contacts=tuple(contact(DAY0 - timedelta(days=1 + i)) for i in range(3)))
    assert R.outreach_budget(ctx(hist=h)) is not None
    old = history(contacts=tuple(contact(DAY0 - timedelta(days=31 + i)) for i in range(3)))
    assert R.outreach_budget(ctx(hist=old)) is None


def test_the_spend_cap_bites_before_the_count_cap_on_an_expensive_channel():
    h = history(contacts=(contact(DAY0 - timedelta(days=5), channel=Channel.HUMAN,
                                  rung=ChannelSeverity.HUMAN_HANDOFF, cost=5000),))
    out = R.outreach_budget(ctx(hist=h))
    assert out is not None and "budget" in out.detail


# --- 45 COOLDOWN_ACTIVE ----------------------------------------------------- #

@pytest.mark.parametrize("days,fires", [(2.99, True), (3.0, False), (3.01, False)])
def test_cooldown_boundary(days, fires):
    h = history(contacts=(contact(DAY0 - timedelta(days=days)),))
    assert (R.cooldown_active(ctx(hist=h)) is not None) is fires


# --- 30 TCCCPR_TIME_BAND ---------------------------------------------------- #

@pytest.mark.parametrize("h,m,fires", [
    (9, 59, True), (10, 0, False), (20, 59, False), (21, 0, True), (23, 59, True),
    (0, 1, True),
])
def test_time_band_boundaries_are_1000_and_2100(h, m, fires):
    """Bands (i) 00:00-06:00, (ii) 06:00-08:00, (iii) 08:00-10:00 and (ix) 21:00-24:00
    are default OFF for ALL customers. That is why the boundary is 10:00, not the
    folk "9 to 9"."""
    p = proposal(scheduled_at=at(h, m))
    out = R.tcccpr_time_band(ctx(p))
    assert (out is not None) is fires, f"{h:02d}:{m:02d}"
    if fires:
        assert out.decision is Decision.MODIFY
        assert out.modified.scheduled_at.hour == 10


def test_time_band_moves_a_late_night_contact_to_the_next_morning():
    p = proposal(scheduled_at=at(22, 30))
    moved = R.tcccpr_time_band(ctx(p)).modified.scheduled_at
    assert (moved.day, moved.hour) == (2, 10)


# --- 25 UPI_AUTOPAY_EXECUTION_WINDOW ---------------------------------------- #

@pytest.mark.parametrize("h,m,blocked", [
    (0, 1, False), (9, 59, False), (10, 0, True), (12, 59, True),
    (13, 0, False), (16, 59, False), (17, 0, True), (21, 29, True),
    (21, 30, False), (23, 59, False),
])
def test_upi_window_boundaries_on_both_sides(h, m, blocked):
    """Permitted BEFORE 10:00, 13:00-17:00, and AFTER 21:30. A MODIFY that fires on a
    time that is actually permitted is worse than no rule at all."""
    p = debit_proposal(scheduled_at=at(h, m))
    out = R.upi_autopay_execution_window(ctx(p))
    assert (out is not None) is blocked, f"{h:02d}:{m:02d}"


def test_the_cold_open_2040_debit_is_rescheduled_into_a_permitted_window():
    p = debit_proposal(scheduled_at=at(20, 40))
    out = R.upi_autopay_execution_window(ctx(p))
    assert out.decision is Decision.MODIFY
    moved = out.modified.scheduled_at
    assert (moved.hour, moved.minute) == (21, 30)


def test_the_upi_window_does_not_apply_to_a_card_debit():
    p = debit_proposal(method=PaymentMethod.CARD_SUBSCRIPTION, scheduled_at=at(20, 40))
    assert R.upi_autopay_execution_window(ctx(p)) is None
