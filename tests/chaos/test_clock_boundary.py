"""The identical batch, run at 09:59 and at 10:01 IST.

TCCCPR Schedule-II band (iii) is 08:00-10:00 and is default OFF. Two minutes apart,
the same batch must produce a different verdict on exactly one rule and an identical
verdict on everything else -- and no contact may execute on the early side.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from src.agent.policy.engine import PolicyGate
from src.core.enums import Decision, RuleName
from src.core.types import IST
from tests.factories import customer, event, history, proposal

BATCH = [
    dict(channel_hint="sms"),
    dict(channel_hint="whatsapp"),
    dict(channel_hint="email"),
]


def _run_at(hour: int, minute: int):
    at = datetime(2026, 9, 4, hour, minute, tzinfo=IST)
    gate = PolicyGate()
    out = []
    for i, _ in enumerate(BATCH):
        p = proposal(scheduled_at=at, attempt_index=i)
        out.append(gate.evaluate(p, event(), customer(), history(now=at), at))
    return at, out


def test_a_contact_never_executes_on_the_early_side_of_the_boundary():
    at, verdicts = _run_at(9, 59)
    for v in verdicts:
        assert v.decision is Decision.MODIFY
        assert v.effective_proposal.scheduled_at.hour == 10
        assert v.effective_proposal.scheduled_at > at


def test_the_two_runs_differ_in_exactly_one_rule():
    _, early = _run_at(9, 59)
    _, late = _run_at(10, 1)
    for a, b in zip(early, late):
        assert {f.rule for f in a.rules_fired} == {RuleName.TCCCPR_TIME_BAND}
        assert b.rules_fired == ()
        assert a.rules_evaluated == b.rules_evaluated


def test_the_boundary_is_not_a_dst_artifact():
    """India has no DST, and IST is UTC+05:30 all year. If this ever changes shape,
    every window rule in the repo is measuring the wrong thing."""
    for month in (1, 4, 7, 10):
        at = datetime(2026, month, 15, 10, 0, tzinfo=IST)
        assert at.utcoffset() == timedelta(hours=5, minutes=30)
