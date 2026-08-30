"""THE ONLY ACTUATOR.

`ExecutedAction` is structurally unconstructible outside this module, enforced twice:
at runtime by `raise_if_not_executor()`, and statically by
`tests/arch/test_i1_executor_is_sole_actuator.py`, which walks the AST of every module
in the tree. A grep is not a proof and a panel knows it.

The executor takes a `PolicyVerdict` and nothing else. If the decision is not ALLOW or
MODIFY it refuses and records the refusal. On MODIFY it executes
`verdict.modified_proposal` and NEVER the original.
"""

from __future__ import annotations

from datetime import datetime
from typing import Mapping

from src.agent.exec.hashing import idempotency_key, proposal_hash
from src.agent.exec.ports import ActionPort, ActionResult, AuditSink
from src.core.config import load_policy
from src.core.enums import (
    CONTACT_ACTIONS,
    MONEY_ACTIONS,
    ActionType,
    Arm,
    Channel,
    Decision,
    Outcome,
    RecordType,
    RuleName,
)
from src.core.types import (
    ActionProposal,
    AuditRecord,
    ExecutedAction,
    Money,
    PolicyVerdict,
    RunId,
    ensure_ist,
    raise_if_not_executor,
)

ACTOR = "executor.v1"


def channel_costs() -> Mapping[str, int]:
    """From config/policy.yaml. Never a literal in code."""
    return load_policy()[RuleName.OUTREACH_BUDGET].params["channel_cost_paise"]


class Executor:
    """One per (run, arm). Holds the idempotency key store for that arm alone."""

    __slots__ = ("_sink", "_port", "_run_id", "_arm", "_seen", "_costs")

    def __init__(self, *, sink: AuditSink, port: ActionPort, run_id: RunId, arm: Arm) -> None:
        self._sink = sink
        self._port = port
        self._run_id = run_id
        self._arm = arm
        self._seen: dict[str, str] = {}          # idempotency_key -> record_id
        self._costs = channel_costs()

    # -- the one entry point ------------------------------------------------- #

    def execute(self, verdict: PolicyVerdict, *, now: datetime) -> ExecutedAction | None:
        now = ensure_ist(now)
        if not verdict.permits_action:
            self._record_refusal(verdict, now)
            return None

        proposal = verdict.effective_proposal
        if proposal.action_type is ActionType.NO_ACTION:
            return None

        key = idempotency_key(
            self._run_id, self._arm, proposal.event_id,
            proposal.action_type, proposal.attempt_index,
        )
        if key in self._seen:
            self._record_no_op(verdict, proposal, key, now)
            return None

        action = ExecutedAction(
            idempotency_key=key,
            event_id=proposal.event_id,
            customer_id=proposal.customer_id,
            action_type=proposal.action_type,
            channel=proposal.channel,
            severity_rung=proposal.severity_rung,
            amount_paise=proposal.amount_paise,
            scheduled_at=proposal.scheduled_at,      # DATA on the record, never in the key
            executed_at=proposal.scheduled_at,
            arm=self._arm,
            run_id=self._run_id,
            attempt_index=proposal.attempt_index,
            verdict_decision=verdict.decision,
            # The EFFECTIVE proposal. On MODIFY this is the replacement, which is what
            # makes I1's hash equality catch the substitution bug.
            proposal_hash=proposal_hash(proposal),
            outcome=Outcome.PENDING,
            body=proposal.body,
        )
        self._seen[key] = self._record_execution(action, proposal, verdict, now)
        result = self._port.perform(action)
        self._record_result(action, result, now, method=proposal.method.value)
        return action

    # -- records: the executor writes, nothing else does --------------------- #

    def _cost(self, proposal: ActionProposal) -> Money:
        if proposal.action_type not in CONTACT_ACTIONS:
            return Money(0)
        return Money(int(self._costs.get(proposal.channel.value, 0)))

    def _new(self, rt: RecordType, *, now: datetime, proposal: ActionProposal,
             payload: dict, actor: str = ACTOR) -> AuditRecord:
        return AuditRecord(
            record_id=self._sink.next_record_id(), record_type=rt,
            logical_ts=now, wall_ts=now,          # wall_ts is NEVER hashed or compared
            run_id=self._run_id, arm=self._arm,
            event_id=proposal.event_id, customer_id=proposal.customer_id,
            actor=actor, inputs_hash=proposal_hash(proposal), payload=payload,
        )

    def _record_refusal(self, verdict: PolicyVerdict, now: datetime) -> None:
        p = verdict.proposal
        self._sink.append(self._new(RecordType.REFUSAL, now=now, proposal=p, payload={
            "action_type": p.action_type.value,
            "decision": verdict.decision.value,
            "rule": verdict.strictest.value if verdict.strictest else "",
            "severity": verdict.severity,
            "citation": verdict.citation,
            "basis": verdict.basis.value if verdict.basis else "",
            "binds": verdict.binds.value,
            "detail": verdict.detail,
            "method": p.method.value,
            "amount_paise": int(p.amount_paise),
            "outcome": Outcome.REFUSED_BY_POLICY.value,
        }))

    def _record_no_op(self, verdict: PolicyVerdict, proposal: ActionProposal,
                      key: str, now: datetime) -> None:
        """Duplicates are logged explicitly. Silently dropping one is how a system
        loses the ability to prove it did not double-charge."""
        self._sink.append(self._new(RecordType.OUTCOME, now=now, proposal=proposal, payload={
            "outcome": Outcome.NO_OP_DUPLICATE.value,
            "idempotency_key": key,
            "first_seen_record_id": self._seen[key],
            "action_type": proposal.action_type.value,
            "method": proposal.method.value,
        }))

    def _record_execution(self, action: ExecutedAction, proposal: ActionProposal,
                          verdict: PolicyVerdict, now: datetime) -> str:
        rec = self._new(RecordType.EXECUTION, now=now, proposal=proposal, payload={
            "idempotency_key": action.idempotency_key,
            "action_type": action.action_type.value,
            "channel": action.channel.value,
            "severity_rung": action.severity_rung.name,
            "purpose": proposal.purpose.value,
            "amount_paise": int(action.amount_paise),
            "scheduled_at": action.scheduled_at.isoformat(),
            "attempt_index": action.attempt_index,
            "method": proposal.method.value,
            "verdict_decision": verdict.decision.value,
            "proposal_hash": action.proposal_hash,
            "cost_paise": int(self._cost(proposal)),
            "outcome": Outcome.PENDING.value,
            "proposer": proposal.proposer,
            "is_contact": action.action_type in CONTACT_ACTIONS,
            "is_money": action.action_type in MONEY_ACTIONS,
            # The body AND the slots it was rendered from. I7 is then checkable from
            # the log alone, months later, without re-rendering anything -- which is
            # the only form of "no ungrounded number was ever sent" that survives
            # the code changing underneath it.
            "body": proposal.body,
            "slots": dict(proposal.slots),
        })
        self._sink.append(rec)
        return rec.record_id

    def _record_result(self, action: ExecutedAction, result: ActionResult,
                       now: datetime, *, method: str) -> None:
        base = AuditRecord(
            record_id=self._sink.next_record_id(), record_type=RecordType.OUTCOME,
            logical_ts=result.recovered_at or action.scheduled_at, wall_ts=now,
            run_id=self._run_id, arm=self._arm, event_id=action.event_id,
            customer_id=action.customer_id, actor="world",
            inputs_hash=action.proposal_hash,
            payload={
                "idempotency_key": action.idempotency_key,
                "action_type": action.action_type.value,
                "outcome": (Outcome.RECOVERED.value if result.recovered_at
                            else Outcome.FAILED.value if action.action_type in MONEY_ACTIONS
                            else Outcome.PENDING.value),
                "recovered_paise": int(result.recovered_paise or 0),
                # The rail. Without it the metrics fold silently drops this record
                # and every debit-driven recovery vanishes from the table.
                "method": method,
                "source": "action",
                # The RAW reply. Uninterpreted, deliberately: the executor records
                # what came back, and `project_history` is the one place that turns
                # it into a promise. Two parsers would be two sources of truth.
                "reply_text": result.reply_text,
                "detail": result.detail,
            },
        )
        self._sink.append(base)
        if result.opted_out:
            # ABSORBING from here. I2 has no expiry and no cooling-off.
            self._sink.append(AuditRecord(
                record_id=self._sink.next_record_id(), record_type=RecordType.OUTCOME,
                logical_ts=action.scheduled_at, wall_ts=now,
                run_id=self._run_id, arm=self._arm, event_id=action.event_id,
                customer_id=action.customer_id, actor="world",
                inputs_hash=action.proposal_hash,
                payload={"outcome": Outcome.OPTED_OUT.value,
                         "channel": action.channel.value, "method": method,
                         "reply_text": result.reply_text},
            ))


def _assert_guard_admits_executor() -> None:
    """Called by the I1 test. A runtime guard nobody exercises is a comment with a
    raise in it -- this is the POSITIVE half of that test, and it must live in this
    module because that is the whole point of the guard."""
    raise_if_not_executor()
