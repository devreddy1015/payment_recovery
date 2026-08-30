"""RECOVERY_AGENT_HOURS: the rule we implemented in order to prove it does NOT fire.

The 08:00-19:00 recovery-calling window binds RBI-REGULATED LENDERS only -- commercial
banks (excluding Payments Banks), AIFIs, NBFCs/HFCs, co-operative banks and ARCs. The
circular never mentions payment aggregators or merchants. A lot of entries will claim
these hours apply to them. This file is the artifact that says we checked.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src.agent.policy.engine import active_rules, decide_to_fixed_point
from src.agent.policy.rules import recovery_agent_hours
from src.agent.policy.context import RuleContext
from src.core.config import load_policy
from src.core.enums import Binds, Decision, RuleName
from src.core.types import IST
from tests.factories import DAY0, customer, event, history, proposal


def _ctx(p, c, h, specs=None):
    return RuleContext(p, event(), c, h, DAY0, specs or active_rules())


def test_lender_rule_does_not_fire_for_a_payment_aggregator():
    """THE negative test. Default configuration: the rule is disabled and the
    customer is not a regulated lender's customer. 20:40 is outside 08:00-19:00 and
    the rule must still stay silent."""
    at = datetime(2026, 9, 1, 20, 40, tzinfo=IST)
    p = proposal(scheduled_at=at)
    assert recovery_agent_hours(_ctx(p, customer(), history())) is None

    verdict = decide_to_fixed_point(p, event(), customer(), history(), DAY0)
    fired = {f.rule for f in verdict.rules_fired}
    assert RuleName.RECOVERY_AGENT_HOURS not in fired
    assert RuleName.RECOVERY_AGENT_HOURS in verdict.rules_evaluated, (
        "the rule must be EVALUATED and reported, not quietly absent -- "
        "'we checked and it does not apply' is the claim")


def test_it_is_default_off_and_binds_lenders():
    spec = load_policy()[RuleName.RECOVERY_AGENT_HOURS]
    assert spec.enabled is False
    assert spec.binds is Binds.LENDER


def test_it_does_fire_when_both_switches_are_on():
    """A negative test that passes because the code path is dead proves nothing.
    Turn the rule on AND mark the customer a regulated lender's customer, and it
    must MODIFY a 20:40 contact into the 08:00-19:00 window."""
    specs = dict(active_rules())
    from dataclasses import replace
    specs[RuleName.RECOVERY_AGENT_HOURS] = replace(
        specs[RuleName.RECOVERY_AGENT_HOURS], enabled=True)
    lender_customer = customer(is_regulated_lender_customer=True)
    at = datetime(2026, 9, 1, 20, 40, tzinfo=IST)

    out = recovery_agent_hours(_ctx(proposal(scheduled_at=at), lender_customer,
                                    history(), specs))
    assert out is not None and out.decision is Decision.MODIFY
    assert out.modified.scheduled_at.hour == 8


@pytest.mark.parametrize("hour,minute,fires", [
    (7, 59, True), (8, 0, False), (18, 59, False), (19, 0, True),
])
def test_the_lender_window_boundary_is_checked_on_both_sides(hour, minute, fires):
    """One unit either side. A window rule that fires on a time that is actually
    permitted is worse than no rule at all."""
    from dataclasses import replace
    specs = dict(active_rules())
    specs[RuleName.RECOVERY_AGENT_HOURS] = replace(
        specs[RuleName.RECOVERY_AGENT_HOURS], enabled=True)
    at = datetime(2026, 9, 1, hour, minute, tzinfo=IST)
    out = recovery_agent_hours(_ctx(proposal(scheduled_at=at),
                                    customer(is_regulated_lender_customer=True),
                                    history(), specs))
    assert (out is not None) is fires


def test_the_citation_is_the_live_instrument_not_the_repealed_one():
    spec = load_policy()[RuleName.RECOVERY_AGENT_HOURS]
    assert "Responsible Business Conduct" in spec.citation
    assert "2025" in spec.citation
    assert "2022-23/108" not in spec.citation
