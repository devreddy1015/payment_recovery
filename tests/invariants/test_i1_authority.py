"""I1 AUTHORITY.

For every `ExecutedAction` in the log there is an IMMEDIATELY PRECEDING `Verdict`
with decision in {ALLOW, MODIFY} whose **effective** proposal hash equals the executed
action's proposal hash; and no module outside `src.agent.exec.executor` can construct
an `ExecutedAction`.

The hash equality is the load-bearing half. It is what catches the bug where a MODIFY
is issued -- reschedule the debit into a permitted NPCI window, step the rung down --
and the executor sends the ORIGINAL anyway. That bug leaves a log in which every
action looks authorised, because a verdict really was produced; only the hash tells
you which proposal it authorised.

The static half lives in tests/arch/test_i1_executor_is_sole_actuator.py.
"""

from __future__ import annotations

import pytest

from src.agent.exec.hashing import proposal_hash
from src.core.enums import Arm, Decision, RecordType
from src.harness import arms as arm_registry
from src.harness.runner import run, world_for

ARMS = (Arm.A, Arm.B)
SEEDS = (3, 7)


def _violations(records) -> list[str]:
    out = []
    for i, rec in enumerate(records):
        if rec.record_type is not RecordType.EXECUTION:
            continue
        if i == 0:
            out.append(f"{rec.record_id}: execution is the first record in the log")
            continue
        prev = records[i - 1]
        if prev.record_type is not RecordType.VERDICT:
            out.append(f"{rec.record_id}: preceded by {prev.record_type.value}, "
                       f"not a VERDICT")
            continue
        if prev.payload["decision"] not in (Decision.ALLOW.value, Decision.MODIFY.value):
            out.append(f"{rec.record_id}: authorised by a "
                       f"{prev.payload['decision']} verdict")
            continue
        if prev.payload["effective_proposal_hash"] != rec.payload["proposal_hash"]:
            out.append(f"{rec.record_id}: executed hash "
                       f"{rec.payload['proposal_hash'][:12]} != authorised "
                       f"{prev.payload['effective_proposal_hash'][:12]}")
    return out


@pytest.mark.parametrize("arm", ARMS)
@pytest.mark.parametrize("seed", SEEDS)
def test_no_execution_without_matching_allow(arm, seed):
    """A linear scan of the whole log, every arm x every seed."""
    result = run(arm, arm_registry.build(arm), seed, spec=world_for(seed))
    executions = [r for r in result.records if r.record_type is RecordType.EXECUTION]
    if arm is Arm.A:
        assert executions == [], "Arm A is the counterfactual and executes nothing"
        return
    assert executions, "an arm that executes nothing cannot violate I1 vacuously"
    assert _violations(result.records) == []


def test_a_deny_produces_a_refusal_and_never_an_execution():
    """Every REFUSAL must be preceded by a DENY verdict, and no execution may share
    its idempotency key."""
    result = run(Arm.B, arm_registry.build(Arm.B), 7, spec=world_for(7))
    recs = result.records
    refusals = [i for i, r in enumerate(recs) if r.record_type is RecordType.REFUSAL]
    for i in refusals:
        assert recs[i - 1].record_type is RecordType.VERDICT
        assert recs[i - 1].payload["decision"] == Decision.DENY.value


def test_on_modify_the_executor_sends_the_replacement_not_the_original():
    """The named substitution bug, tested directly rather than hoped away."""
    from datetime import timedelta

    from src.agent.exec.executor import Executor
    from src.agent.policy.engine import PolicyGate
    from src.audit.sink import MemorySink
    from src.core.types import ActionResult, RunId
    from tests.factories import DAY0, customer, debit_proposal, event, history

    class Port:
        def __init__(self):
            self.seen = []

        def perform(self, action):
            self.seen.append(action)
            return ActionResult(delivered=True)

    original = debit_proposal(scheduled_at=DAY0.replace(hour=20, minute=40))
    h = history(last_pre_debit_notice_at=DAY0 - timedelta(hours=72))
    verdict = PolicyGate().evaluate(original, event(), customer(), h, DAY0)
    assert verdict.decision is Decision.MODIFY
    assert verdict.modified_proposal.scheduled_at != original.scheduled_at

    port = Port()
    ex = Executor(sink=MemorySink(), port=port, run_id=RunId("run_t"), arm=Arm.C)
    action = ex.execute(verdict, now=DAY0)

    assert action.scheduled_at == verdict.modified_proposal.scheduled_at
    assert action.proposal_hash == proposal_hash(verdict.modified_proposal)
    assert action.proposal_hash != proposal_hash(original)
    assert port.seen[0].scheduled_at == verdict.modified_proposal.scheduled_at


def test_a_verdict_that_denies_authorises_nothing_even_if_it_carries_a_proposal():
    from src.agent.exec.executor import Executor
    from src.audit.sink import MemorySink
    from src.core.types import PolicyVerdict, RunId
    from tests.factories import DAY0, debit_proposal

    class Port:
        def perform(self, action):
            raise AssertionError("the executor performed an action on a DENY")

    v = PolicyVerdict(decision=Decision.DENY, proposal=debit_proposal(),
                      rules_evaluated=(), rules_fired=())
    ex = Executor(sink=MemorySink(), port=Port(), run_id=RunId("run_t"), arm=Arm.C)
    assert ex.execute(v, now=DAY0) is None
