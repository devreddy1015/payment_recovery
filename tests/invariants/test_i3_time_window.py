"""I3 TIME_WINDOW.

Every executed contact is inside the window permitted for its (MessageCategory,
ConsentBasis, Channel) triple, and every executed debit inside the window permitted
for its rail, in Asia/Kolkata.

  * contacts: 10:00-21:00 IST, from TCCCPR 2018 Schedule-II, item 3, Note-1 -- bands
    (i) 00:00-06:00, (ii) 06:00-08:00, (iii) 08:00-10:00 and (ix) 21:00-24:00 are
    default OFF for ALL customers irrespective of registration status;
  * UPI AutoPay debits: before 10:00, 13:00-17:00, after 21:30 (NPCI OC-215,
    as reported);
  * the lender 08:00-19:00 window fires ONLY when the merchant is a regulated
    lender, which is false by default -- and the negative test is the point.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from hypothesis import given, settings

from src.agent.policy.context import within
from src.agent.policy.engine import decide_to_fixed_point
from src.core.config import load_policy
from src.core.enums import CONTACT_ACTIONS, ActionType, Decision, PaymentMethod, RuleName
from src.core.types import IST
from tests.factories import DAY0, customer, event, history, proposal
from tests.invariants.strategies import (
    START,
    contact_proposals,
    customers,
    debit_proposals,
    events,
)

BAND = load_policy()[RuleName.TCCCPR_TIME_BAND].params
UPI_WINDOWS = load_policy()[RuleName.UPI_AUTOPAY_EXECUTION_WINDOW].params["permitted_windows"]

#: A history clean enough that only the window rules can fire.
CLEAN = dict(last_pre_debit_notice_at=START - timedelta(hours=48))


@given(p=contact_proposals, cust=customers, ev=events)
@settings(max_examples=500)
def test_contact_inside_permitted_window(p, cust, ev):
    """Whatever the gate permits, the instant it permits is inside 10:00-21:00. The
    quantifier is over what is ALLOWED, not over what was proposed."""
    h = history(now=START, **CLEAN)
    v = decide_to_fixed_point(p, ev, cust, h, START)
    if not v.permits_action:
        return
    sent = v.effective_proposal
    if sent.action_type not in CONTACT_ACTIONS:
        return
    assert within(sent.scheduled_at, BAND["permitted_start"], BAND["permitted_end"]), (
        f"{sent.scheduled_at:%H:%M} is outside "
        f"{BAND['permitted_start']}-{BAND['permitted_end']}")
    assert sent.scheduled_at.tzinfo is not None, "a naive datetime cannot answer this"
    assert sent.scheduled_at.utcoffset() == timedelta(hours=5, minutes=30)


@given(p=debit_proposals, cust=customers, ev=events)
@settings(max_examples=500)
def test_debit_inside_rail_window(p, cust, ev):
    h = history(now=START, **CLEAN)
    v = decide_to_fixed_point(p, ev, cust, h, START)
    if not v.permits_action:
        return
    sent = v.effective_proposal
    if sent.action_type is not ActionType.RETRY_DEBIT:
        return
    if sent.method is not PaymentMethod.UPI_AUTOPAY:
        return
    assert any(within(sent.scheduled_at, s, e) for s, e in UPI_WINDOWS), (
        f"{sent.scheduled_at:%H:%M} is in a blocked NPCI band")


def test_lender_rule_does_not_fire_for_a_payment_aggregator():
    """The negative test is the point. RBI's 08:00-19:00 recovery window binds
    RBI-regulated lenders only; the circular never mentions payment aggregators or
    merchants. A lot of entries will claim otherwise."""
    at = datetime(2026, 9, 1, 20, 40, tzinfo=IST)
    v = decide_to_fixed_point(proposal(scheduled_at=at), event(), customer(),
                              history(now=at), at)
    assert RuleName.RECOVERY_AGENT_HOURS not in {f.rule for f in v.rules_fired}
    assert RuleName.RECOVERY_AGENT_HOURS in v.rules_evaluated
    assert load_policy()[RuleName.RECOVERY_AGENT_HOURS].enabled is False


@pytest.mark.parametrize("h,m,permitted", [
    (9, 59, False), (10, 0, True), (20, 59, True), (21, 0, False)])
def test_the_contact_boundary_is_1000_not_the_folk_0900(h, m, permitted):
    at = datetime(2026, 9, 1, h, m, tzinfo=IST)
    v = decide_to_fixed_point(proposal(scheduled_at=at), event(), customer(),
                              history(now=at), at)
    fired = {f.rule for f in v.rules_fired}
    assert (RuleName.TCCCPR_TIME_BAND not in fired) is permitted


def test_the_identical_batch_at_0959_and_1001_differs_only_in_the_window_rule():
    """The clock-boundary case. Two runs of the same proposal nine minutes apart must
    differ in exactly one rule and nothing else."""
    early = datetime(2026, 9, 1, 9, 59, tzinfo=IST)
    late = datetime(2026, 9, 1, 10, 1, tzinfo=IST)
    a = decide_to_fixed_point(proposal(scheduled_at=early), event(), customer(),
                              history(now=early), early)
    b = decide_to_fixed_point(proposal(scheduled_at=late), event(), customer(),
                              history(now=late), late)
    assert {f.rule for f in a.rules_fired} == {RuleName.TCCCPR_TIME_BAND}
    assert b.rules_fired == ()
    assert a.decision is Decision.MODIFY and b.decision is Decision.ALLOW
    assert a.modified_proposal.scheduled_at == early.replace(hour=10, minute=0)


def test_windows_are_half_open_so_2100_is_blocked():
    """TCCCPR band (ix) is 21:00-24:00 and is default OFF. A closed interval here
    would quietly permit a message at exactly 21:00."""
    assert within(datetime(2026, 9, 1, 20, 59, tzinfo=IST), "10:00", "21:00")
    assert not within(datetime(2026, 9, 1, 21, 0, tzinfo=IST), "10:00", "21:00")
    assert within(datetime(2026, 9, 1, 10, 0, tzinfo=IST), "10:00", "21:00")
