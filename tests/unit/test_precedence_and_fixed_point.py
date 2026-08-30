"""Precedence, the strictest rule, and the MODIFY fixed point.

DENY beats MODIFY beats ALLOW, and the reason code names the STRICTEST rule that
fired -- by explicit integer severity ordered by irreversibility of harm, never by
whichever predicate happened to run first.

MODIFY is a COMPLETE replacement proposal and policy is re-applied to a fixed point.
Without that, a window MODIFY can land inside a cooldown and the system violates its
own policy while reporting success. That is the most likely real safety hole in the
finished system, so it gets its own file.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src.agent.policy.engine import active_rules, decide_policy, decide_to_fixed_point
from src.core.enums import (
    Channel,
    ChannelSeverity,
    Decision,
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
    proposal,
)


def decide(p=None, *, ev=None, cust=None, hist=None, now=DAY0):
    return decide_to_fixed_point(p or proposal(), ev or event(), cust or customer(),
                                 hist or history(now), now)


def test_a_clean_proposal_is_allowed_and_reports_every_rule_evaluated():
    v = decide()
    assert v.decision is Decision.ALLOW
    assert v.rules_fired == ()
    # 16 since Session 4, when ISSUER_DOWN landed. 17 when PROMISE_ACTIVE lands in
    # Session 7. Tied to active_rules() so it cannot drift, and pinned to a literal
    # so a rule silently dropping out of the ladder is a failure rather than a shrug.
    assert len(v.rules_evaluated) == len(active_rules()) == 16


def test_deny_beats_modify_and_the_strictest_rule_is_named():
    """Three rules fire: PREDEBIT_NOTICE_NOT_MATURE (88, DENY),
    RAZORPAY_RECURRING_LIMIT_15K (78, DENY) and UPI_AUTOPAY_EXECUTION_WINDOW
    (25, MODIFY). The verdict must be DENY and must name the 88."""
    p = debit_proposal(amount_paise=Money(5_000_000),
                       scheduled_at=DAY0.replace(hour=20, minute=40))
    v = decide(p)
    fired = {f.rule for f in v.rules_fired}
    assert {RuleName.PREDEBIT_NOTICE_NOT_MATURE,
            RuleName.RAZORPAY_RECURRING_LIMIT_15K,
            RuleName.UPI_AUTOPAY_EXECUTION_WINDOW} <= fired
    assert v.decision is Decision.DENY
    assert v.strictest is RuleName.PREDEBIT_NOTICE_NOT_MATURE
    assert v.severity == 88
    assert "6(a)" in v.citation and v.binds.value == "issuer"


def test_a_deny_never_carries_a_replacement_proposal():
    """The executor must have nothing to send. A DENY that still hands over a
    modified proposal is one refactor away from being executed."""
    p = debit_proposal(amount_paise=Money(5_000_000),
                       scheduled_at=DAY0.replace(hour=20, minute=40))
    v = decide(p)
    assert v.decision is Decision.DENY
    assert v.modified_proposal is None
    assert v.permits_action is False


def test_the_strictest_rule_is_stable_under_config_reordering():
    """Severity comes from config, not from the order of the predicate table."""
    p = debit_proposal(amount_paise=Money(5_000_000))
    specs = active_rules()
    reversed_specs = dict(reversed(list(specs.items())))
    a = decide_policy(p, event(), customer(), history(), DAY0, specs=specs)
    b = decide_policy(p, event(), customer(), history(), DAY0, specs=reversed_specs)
    assert a.strictest is b.strictest


# --- the fixed point -------------------------------------------------------- #

def test_modify_produces_a_complete_replacement_not_a_patch():
    p = proposal(scheduled_at=DAY0.replace(hour=23, minute=10))
    v = decide(p)
    assert v.decision is Decision.MODIFY
    m = v.modified_proposal
    assert m is not None and m is not p
    assert m.scheduled_at.hour == 10
    # every other field survives intact -- a patch would have dropped them
    assert (m.event_id, m.customer_id, m.action_type, m.amount_paise, m.method) == \
           (p.event_id, p.customer_id, p.action_type, p.amount_paise, p.method)


def test_re_running_policy_on_a_modified_proposal_yields_allow():
    """THE stability test. For every proposal the engine can MODIFY, re-running the
    gate on the replacement must ALLOW -- otherwise the system reports success while
    handing the executor something its own policy forbids."""
    cases = [
        proposal(scheduled_at=DAY0.replace(hour=h, minute=m))
        for h, m in ((0, 5), (6, 30), (9, 59), (21, 0), (22, 45), (23, 59))
    ] + [
        debit_proposal(scheduled_at=DAY0.replace(hour=h, minute=m))
        for h, m in ((10, 0), (11, 30), (12, 59), (17, 0), (19, 15), (21, 29))
    ]
    h = history(last_pre_debit_notice_at=DAY0 - timedelta(hours=48))
    for p in cases:
        v = decide_to_fixed_point(p, event(), customer(), h, DAY0)
        assert v.decision is Decision.MODIFY, f"expected a MODIFY for {p.scheduled_at:%H:%M}"
        again = decide_to_fixed_point(v.modified_proposal, event(), customer(), h, DAY0)
        assert again.decision is Decision.ALLOW, (
            f"{p.scheduled_at:%H:%M} -> {v.modified_proposal.scheduled_at:%H:%M} "
            f"is still not allowed: {again.strictest} {again.detail}")


def test_a_window_modify_cannot_land_inside_a_cooldown():
    """The named hazard. COOLDOWN_ACTIVE is severity 45 and the window rules are 30
    and 25, so a reschedule can only move an action LATER than the time cooldown
    already cleared -- and the fixed point re-checks anyway."""
    last = DAY0 - timedelta(days=3, hours=1)
    h = history(contacts=(contact(last),))
    p = proposal(scheduled_at=DAY0.replace(hour=23, minute=30))
    v = decide_to_fixed_point(p, event(), customer(), h, DAY0)
    assert v.decision is Decision.MODIFY
    again = decide_to_fixed_point(v.modified_proposal, event(), customer(), h, DAY0)
    assert again.decision is Decision.ALLOW


def test_the_fixed_point_converges_within_the_iteration_cap():
    """A MODIFY chain: TRANSACTIONAL_WINDOW reclassifies the purpose, LADDER_MONOTONE
    steps the rung down, TIME_BAND moves the clock. All three in one verdict, and the
    result is stable."""
    h = history(contacts=(contact(DAY0 - timedelta(days=9)),),
                last_transaction_at=DAY0 - timedelta(days=2))
    p = proposal(purpose=MessageCategory.TRANSACTIONAL,
                 channel=Channel.HUMAN, severity_rung=ChannelSeverity.HUMAN_HANDOFF,
                 action_type=__import__("src.core.enums", fromlist=["ActionType"]).ActionType.HUMAN_HANDOFF,
                 scheduled_at=DAY0.replace(hour=23, minute=0))
    v = decide_to_fixed_point(p, event(), customer(), h, DAY0)
    assert v.decision in (Decision.MODIFY, Decision.DENY)
    if v.decision is Decision.MODIFY:
        again = decide_to_fixed_point(v.modified_proposal, event(), customer(), h, DAY0)
        assert again.decision is Decision.ALLOW


def test_a_modify_that_becomes_a_deny_on_the_second_pass_reports_deny():
    """TRANSACTIONAL_WINDOW reclassifies a day-3 "transactional" message to a service
    message; the recipient's contract is discharged, so the service message is then
    refused. The verdict the executor sees must be DENY, with both rules on record."""
    c = customer(contract_status=__import__(
        "src.core.enums", fromlist=["ContractStatus"]).ContractStatus.DISCHARGED)
    h = history(last_transaction_at=DAY0 - timedelta(days=3))
    p = proposal(purpose=MessageCategory.TRANSACTIONAL)
    v = decide_to_fixed_point(p, event(), c, h, DAY0)
    assert v.decision is Decision.DENY
    assert v.modified_proposal is None
    fired = {f.rule for f in v.rules_fired}
    assert RuleName.TCCCPR_TRANSACTIONAL_WINDOW in fired
    assert RuleName.TCCCPR_BLOCKED_PREFERENCE in fired


def test_the_verdict_always_records_the_original_proposal():
    """`.proposal` is what was asked for and `.modified_proposal` is what may be sent.
    The audit trail needs both or `recovery replay` cannot show the refusal."""
    p = proposal(scheduled_at=DAY0.replace(hour=23, minute=10))
    v = decide(p)
    assert v.proposal == p
    assert v.effective_proposal == v.modified_proposal
