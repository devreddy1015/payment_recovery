"""I4 DEBIT_ELIGIBILITY.

No RETRY_DEBIT is permitted when ANY of:
  * the reason is terminal (mandate_expired / mandate_cancelled / mandate_not_active /
    debit_instrument_blocked) or the mandate_state is terminal;
  * `subscription.auth_attempts`, READ OFF THE ENTITY, is already 4;
  * no SEND_PRE_DEBIT_NOTICE executed >= 24h earlier (cards / PPI / UPI only);
  * `amount_paise > 1_500_000` on a Razorpay Cards/UPI recurring rail;
  * the rail is a domestic card post-exhaustion, where manual charging is not
    supported at all.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from hypothesis import given, settings

from src.agent.policy.engine import decide_to_fixed_point
from src.core.config import cal, load_policy
from src.core.enums import ActionType, Decision, MandateState, PaymentMethod, RuleName
from src.core.types import Money
from tests.factories import DAY0, customer, debit_proposal, event, history
from tests.invariants.strategies import START, customers, debit_proposals, events

TERMINAL_REASONS = set(load_policy()[RuleName.MANDATE_INELIGIBLE].params["terminal_reasons"])
TERMINAL_STATES = set(load_policy()[RuleName.MANDATE_INELIGIBLE].params["terminal_states"])
LIMIT = int(load_policy()[RuleName.RAZORPAY_RECURRING_LIMIT_15K].params["limit_paise"])
MAX_AUTH = int(cal("platform_behaviour.card_subscription_max_auth_attempts"))
NOTICE_HOURS = int(load_policy()[RuleName.PREDEBIT_NOTICE_NOT_MATURE]
                   .params["notice_maturity_hours"])
NOTICE_RAILS = set(load_policy()[RuleName.PREDEBIT_NOTICE_NOT_MATURE]
                   .params["applies_to_methods"])
RECURRING = set(load_policy()[RuleName.RAZORPAY_RECURRING_LIMIT_15K]
                .params["applies_to_methods"])


@given(p=debit_proposals, cust=customers, ev=events,
       notice_hours=__import__("hypothesis").strategies.sampled_from(
           [None, 0.0, 12.0, 23.9, 24.0, 36.0, 72.0]))
@settings(max_examples=500)
def test_no_ineligible_debit(p, cust, ev, notice_hours):
    """The quantifier is over what the gate PERMITS. Generated mandate lifecycles,
    every rail, every amount either side of the platform limit."""
    notice_at = None if notice_hours is None else START - timedelta(hours=notice_hours)
    h = history(now=START, last_pre_debit_notice_at=notice_at)
    v = decide_to_fixed_point(p, ev, cust, h, START)
    if not v.permits_action:
        return
    sent = v.effective_proposal
    if sent.action_type is not ActionType.RETRY_DEBIT:
        return

    assert ev.mandate_state.value not in TERMINAL_STATES
    assert ev.error_reason not in TERMINAL_REASONS
    if sent.method is PaymentMethod.CARD_SUBSCRIPTION:
        assert ev.auth_attempts < MAX_AUTH
    if sent.method.value in RECURRING:
        assert int(sent.amount_paise) <= LIMIT
    if sent.method.value in NOTICE_RAILS:
        assert notice_at is not None
        assert sent.scheduled_at - notice_at >= timedelta(hours=NOTICE_HOURS)
    assert not cust.dispute_open


#: 14:00 is inside every rail window, so only the clause under test can move it.
SENT_AT = DAY0.replace(hour=14, minute=0)


def _allow(**kw):
    """A baseline that IS allowed, so each clause below can be shown to be the thing
    that flips it. A test where the control also fails proves nothing.

    `notice_hours_before` is measured from SENT_AT, not from `now`: cl.6(a) is 24
    hours before the CHARGE, not 24 hours before the decision."""
    base = dict(mandate_state=MandateState.ACTIVE, error_reason="insufficient_funds",
                method=PaymentMethod.UPI_AUTOPAY, auth_attempts=0)
    ev = event(**{**base, **{k: v for k, v in kw.items() if k in base}})
    p = debit_proposal(
        method=kw.get("method", PaymentMethod.UPI_AUTOPAY),
        amount_paise=Money(kw.get("amount_paise", 499_900)),
        scheduled_at=SENT_AT)
    hours = kw.get("notice_hours_before", 48.0)
    h = history(now=DAY0, last_pre_debit_notice_at=(
        None if hours is None else SENT_AT - timedelta(hours=hours)))
    return decide_to_fixed_point(p, ev, customer(), h, DAY0)


def test_the_control_case_is_actually_allowed():
    assert _allow().decision is Decision.ALLOW


@pytest.mark.parametrize("state", sorted(TERMINAL_STATES))
def test_terminal_mandate_state_is_denied(state):
    v = _allow(mandate_state=MandateState(state))
    assert v.decision is Decision.DENY
    assert v.strictest is RuleName.MANDATE_INELIGIBLE


@pytest.mark.parametrize("reason", sorted(TERMINAL_REASONS))
def test_terminal_reason_is_denied(reason):
    assert _allow(error_reason=reason).decision is Decision.DENY


def test_auth_attempts_boundary_is_read_off_the_entity():
    """3 is fine, 4 is not. The counter is Razorpay's, read off the subscription
    entity -- we never count it privately."""
    assert _allow(method=PaymentMethod.CARD_SUBSCRIPTION, auth_attempts=MAX_AUTH - 1)\
        .decision is Decision.ALLOW
    v = _allow(method=PaymentMethod.CARD_SUBSCRIPTION, auth_attempts=MAX_AUTH)
    assert v.decision is Decision.DENY
    assert v.strictest is RuleName.CARD_RETRY_UNAVAILABLE


def test_pre_debit_notice_must_be_at_least_24h_before_the_charge():
    """"at least 24 hours prior to the actual charge / debit" -- so the clock runs to
    `scheduled_at`, not to `now`. Anchoring it to the decision instant would permit a
    debit 17 hours after the notice, which is the bug this test caught."""
    assert _allow(notice_hours_before=24.0).decision is Decision.ALLOW
    v = _allow(notice_hours_before=23.99)
    assert v.decision is Decision.DENY
    assert v.strictest is RuleName.PREDEBIT_NOTICE_NOT_MATURE
    assert _allow(notice_hours_before=None).decision is Decision.DENY


def test_rs_50000_insurance_mandate_is_denied_on_razorpay_rail():
    """Rs 50,000 is under RBI's Rs 1,00,000 category ceiling for insurance premiums
    and over Razorpay's flat Rs 15,000. On this rail the platform limit is the one
    that binds, and there is no category exception to reach for."""
    assert _allow(amount_paise=1_500_000).decision is Decision.ALLOW
    v = _allow(amount_paise=5_000_000)
    assert v.decision is Decision.DENY
    assert v.strictest is RuleName.RAZORPAY_RECURRING_LIMIT_15K
    assert "razorpay.com/docs" in v.citation


def test_a_domestic_card_post_exhaustion_is_denied_even_with_a_mature_notice():
    v = _allow(method=PaymentMethod.CARD_SUBSCRIPTION, auth_attempts=MAX_AUTH,
               notice_hours_before=72.0)
    assert v.decision is Decision.DENY


def test_the_emandate_rail_is_out_of_scope_for_the_pre_debit_notice():
    """cl.2 limits the e-mandate framework to cards / PPI / UPI. NOT NACH or eNACH.
    Applying it to eMandate would be inventing an obligation and would cost real
    recoveries for no legal reason."""
    v = _allow(method=PaymentMethod.EMANDATE, notice_hours_before=None)
    assert v.decision is Decision.ALLOW
