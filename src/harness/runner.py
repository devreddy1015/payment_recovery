"""The day loop. Every arm goes through THIS function and no other.

If Arm C beats Arm B, that difference is a difference in the decision, because there
is exactly one place where a decision is turned into an outcome and both arms pass
through it. A second code path per arm would make every number in the repo an
artefact of the plumbing.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Sequence

from src.agent.exec.executor import Executor
from src.agent.policy.base import Gate, NullPolicy
from src.harness.arms import gate_for as arm_gate_for
from src.audit.projection import project_history
from src.audit.sink import BROADCAST, MemorySink
from src.core.enums import Arm, Outcome, RecordType
from src.core.types import (
    ActionResult,
    EventHistory,
    AuditRecord,
    CustomerId,
    EventId,
    ExecutedAction,
    Money,
    RunId,
)
from src.harness.clock import day_instants
from src.harness.metrics import ArmMetrics, accumulate
from src.harness.protocol import Decider
from src.harness.rng import derive, run_id as make_run_id
from src.sim.spec import WorldSpec, generate
from src.sim.world import WorldRuntime

MODIFY_ITERATION_CAP = 2


class SimulatedCrash(RuntimeError):
    """Injected at an ENUMERATED record index, never a random one. A repo whose
    headline claim is determinism does not kill itself at a random point and then
    assert same-seed equality."""


class CrashingSink:
    """Wraps a sink and raises after N appends. `kill_after` is a step INDEX from
    config/chaos.yaml, enumerated and committed."""

    __slots__ = ("_inner", "_kill_after", "_n")

    def __init__(self, inner, kill_after: int) -> None:
        self._inner, self._kill_after, self._n = inner, kill_after, 0

    def append(self, record) -> None:
        if self._n >= self._kill_after:
            raise SimulatedCrash(f"injected crash after {self._n} records")
        self._inner.append(record)
        self._n += 1

    def records(self):
        return self._inner.records()

    def for_customer(self, customer_id: str):
        return self._inner.for_customer(customer_id)

    def next_record_id(self) -> str:
        return self._inner.next_record_id()


class HistoryCache:
    """Memoises the ONE fold on its own inputs.

    `project_history` is called once per open case per day, and most days most
    customers gained no new records, so the fold was re-parsing the same ISO strings
    ~20,000 times a run. This is a memo on a pure function keyed by (customer, number
    of records), not a second source of state: `now` is re-applied on every hit, and
    a single appended record invalidates the entry.
    """

    __slots__ = ("_sink", "_cache")

    def __init__(self, sink: MemorySink) -> None:
        self._sink = sink
        self._cache: dict[str, tuple[int, EventHistory]] = {}

    def get(self, customer_id: CustomerId, now: datetime) -> EventHistory:
        records = self._sink.for_customer(customer_id)
        hit = self._cache.get(customer_id)
        if hit is not None and hit[0] == len(records):
            return replace(hit[1], now=now)
        history = project_history(records, customer_id, now)
        self._cache[customer_id] = (len(records), history)
        return history


class WorldActionPort:
    """The harness's implementation of the agent's `ActionPort`. This class is the
    ONLY place where a decision touches the world, and it lives on the harness side
    of the firewall so that `src/agent/**` never names `src/sim/**`."""

    __slots__ = ("_world",)

    def __init__(self, world: WorldRuntime) -> None:
        self._world = world

    def perform(self, action: ExecutedAction) -> ActionResult:
        return self._world.perform(action)


@dataclass(frozen=True, slots=True)
class RunResult:
    arm: Arm
    seed: int
    run_id: RunId
    metrics: ArmMetrics
    records: Sequence[AuditRecord]


def world_for(seed: int) -> WorldSpec:
    """Ground truth is a function of the SEED ALONE, so every arm faces the same
    world. This is the whole basis of the paired comparison."""
    return generate(seed, derive("world", seed))


def _observe(sink: MemorySink, *, run_id: RunId, arm: Arm, now: datetime,
             event, customer) -> None:
    sink.append(AuditRecord(
        record_id=sink.next_record_id(), record_type=RecordType.EVENT_OBSERVED,
        logical_ts=event.occurred_at, wall_ts=now, run_id=run_id, arm=arm,
        event_id=event.event_id, customer_id=event.customer_id, actor="world",
        inputs_hash=event.payment_id,
        payload={
            "kind": "failure", "surface": event.surface.value, "method": event.method.value,
            "amount_paise": int(event.amount_paise), "error_code": event.error_code,
            "error_source": event.error_source, "error_step": event.error_step,
            "error_reason": event.error_reason, "auth_attempts": event.auth_attempts,
            "mandate_state": event.mandate_state.value,
            "notification_object_present": event.notification_object_present,
            "dispute_open": customer.dispute_open,
            "merchant_name": event.merchant_name,
            "instrument": dict(event.instrument),
        },
    ))


def _proposal_and_verdict(sink, *, run_id: RunId, arm: Arm, now: datetime,
                          proposal, verdict) -> None:
    """One record per proposal and one per verdict, written BEFORE the executor runs.

    I1 says every ExecutedAction is IMMEDIATELY PRECEDED by a verdict whose EFFECTIVE
    proposal hash equals the executed action's. That is only checkable if the verdict
    is in the log, next to the execution, carrying the hash of what it authorised --
    which on a MODIFY is the replacement, not the original. That equality is what
    catches the bug where a MODIFY is issued and the executor sends the original.
    """
    from src.agent.exec.hashing import proposal_hash

    sink.append(AuditRecord(
        record_id=sink.next_record_id(), record_type=RecordType.PROPOSAL,
        logical_ts=proposal.scheduled_at, wall_ts=now, run_id=run_id, arm=arm,
        event_id=proposal.event_id, customer_id=proposal.customer_id,
        actor=proposal.proposer, inputs_hash=proposal_hash(proposal),
        payload={"action_type": proposal.action_type.value,
                 "scheduled_at": proposal.scheduled_at.isoformat(),
                 "amount_paise": int(proposal.amount_paise),
                 "channel": proposal.channel.value,
                 "severity_rung": proposal.severity_rung.name,
                 "purpose": proposal.purpose.value,
                 "attempt_index": proposal.attempt_index,
                 "method": proposal.method.value,
                 "rationale": proposal.rationale}))

    effective = verdict.effective_proposal
    sink.append(AuditRecord(
        record_id=sink.next_record_id(), record_type=RecordType.VERDICT,
        logical_ts=effective.scheduled_at, wall_ts=now, run_id=run_id, arm=arm,
        event_id=proposal.event_id, customer_id=proposal.customer_id,
        actor="policy.v1", inputs_hash=proposal_hash(proposal),
        payload={"decision": verdict.decision.value,
                 "effective_proposal_hash": proposal_hash(effective),
                 "strictest": verdict.strictest.value if verdict.strictest else "",
                 "severity": verdict.severity, "citation": verdict.citation,
                 "basis": verdict.basis.value if verdict.basis else "",
                 "binds": verdict.binds.value, "detail": verdict.detail,
                 "rules_evaluated": len(verdict.rules_evaluated),
                 "rules_fired": [
                     {"rule": f.rule.value, "decision": f.decision.value,
                      "severity": f.severity, "basis": f.basis.value,
                      "citation": f.citation, "binds": f.binds.value,
                      "detail": f.detail,
                      "confidence": f.confidence.value if f.confidence else None,
                      "effective_date": f.effective_date}
                     for f in verdict.rules_fired],
                 "method": proposal.method.value}))


def _defer(sink, *, run_id: RunId, arm: Arm, now: datetime, verdict) -> bool:
    """An action scheduled for a LATER DAY is not executed today.

    It is re-decided on the day it lands, against the history as it stands then. That
    is what a scheduler does, and skipping it opened a real hole: a message
    MODIFY-rescheduled into tomorrow was executed tonight, so a customer who opted out
    at 20:40 could still receive a message stamped 11:00 the following morning --
    after the opt-out in LOGICAL time, which is the only time that matters here.

    Within a day, an action may be placed at any hour: the tick is one decision
    instant for the whole day, and ordering inside it is by `scheduled_at`.
    """
    if not verdict.permits_action:
        return False
    at = verdict.effective_proposal.scheduled_at
    if at.date() <= now.date():
        return False
    sink.append(AuditRecord(
        record_id=sink.next_record_id(), record_type=RecordType.OUTCOME,
        logical_ts=now, wall_ts=now, run_id=run_id, arm=arm,
        event_id=verdict.effective_proposal.event_id,
        customer_id=verdict.effective_proposal.customer_id,
        actor="scheduler", inputs_hash="",
        payload={"outcome": Outcome.PENDING.value, "deferred_to": at.isoformat(),
                 "method": verdict.effective_proposal.method.value,
                 "action_type": verdict.effective_proposal.action_type.value,
                 "detail": "scheduled for a later day; re-decided on the day it lands"}))
    return True


def _recovery(sink: MemorySink, *, run_id: RunId, arm: Arm, now: datetime,
              event_id: EventId, customer_id: CustomerId, paise: Money,
              method: str, source: str) -> None:
    sink.append(AuditRecord(
        record_id=sink.next_record_id(), record_type=RecordType.OUTCOME,
        logical_ts=now, wall_ts=now, run_id=run_id, arm=arm,
        event_id=event_id, customer_id=customer_id, actor="world", inputs_hash="",
        payload={"outcome": Outcome.RECOVERED.value, "recovered_paise": int(paise),
                 "method": method, "source": source},
    ))


def run(arm: Arm, decider: Decider, seed: int, *, gate: Gate | None = None,
        spec: WorldSpec | None = None, prefix: str = "run",
        sink: object | None = None) -> RunResult:
    """One arm, one seed, one identical code path.

    `sink` defaults to an in-memory one. Pass a `JsonlSink` to make the run durable,
    and a `JsonlSink(resume=True)` to resume a crashed one: the executor and the world
    then re-derive everything from day 0 and the sink verifies each replayed record
    against what the log already holds before skipping it. NOTHING in the executor
    knows about resume -- that is the whole point of there being one source of state.
    """
    spec = spec or world_for(seed)
    gate = gate if gate is not None else arm_gate_for(arm)
    rid = make_run_id(prefix, seed)
    sink = sink if sink is not None else MemorySink()
    world = WorldRuntime(spec, arm, lambda key: derive(rid, arm.value, key))
    executor = Executor(sink=sink, port=WorldActionPort(world), run_id=rid, arm=arm)
    histories = HistoryCache(sink)

    for d in spec.downtimes:
        sink.append(AuditRecord(
            record_id=sink.next_record_id(), record_type=RecordType.EVENT_OBSERVED,
            logical_ts=d.started_at, wall_ts=d.started_at, run_id=rid, arm=arm,
            event_id=EventId(d.downtime_id), customer_id=BROADCAST, actor="world",
            inputs_hash=d.downtime_id,
            payload={"kind": "downtime", "downtime_id": d.downtime_id,
                     "method": d.method.value, "severity": d.severity, "status": d.status,
                     "instrument": dict(d.instrument),
                     "started_at": d.started_at.isoformat(),
                     "resolved_at": d.resolved_at.isoformat() if d.resolved_at else None},
        ))

    for day, now in enumerate(day_instants(spec.start, spec.horizon_days)):
        for case in spec.cases_on(day):
            _observe(sink, run_id=rid, arm=arm, now=now,
                     event=case.event, customer=spec.customers[case.event.customer_id])
        world.open_cases_for(day)

        # Organic recovery FIRST, before any decision, so the draw cannot depend on
        # what the arm chose to do. This is what keeps the arms paired.
        for eid, paise, at in world.tick_organic(day, now):
            cs = world.case(eid)
            _recovery(sink, run_id=rid, arm=arm, now=at, event_id=eid,
                      customer_id=cs.case.customer_id, paise=paise,
                      method=cs.case.method.value, source="organic")
        for eid, paise, at in world.tick_promised_payments(day, now):
            cs = world.case(eid)
            _recovery(sink, run_id=rid, arm=arm, now=at, event_id=eid,
                      customer_id=cs.case.customer_id, paise=paise,
                      method=cs.case.method.value, source="contact_conversion")

        for eid in world.open_case_ids(day):
            cs = world.case(eid)
            if cs.closed:
                continue
            event = world.event_view(eid)
            customer = spec.customers[event.customer_id]
            history = histories.get(event.customer_id, now)
            rng = derive(rid, arm.value, eid, day)
            for proposal in decider.decide(event, customer, history, now, rng):
                verdict = _to_fixed_point(gate, proposal, event, customer, history, now)
                _proposal_and_verdict(sink, run_id=rid, arm=arm, now=now,
                                      proposal=proposal, verdict=verdict)
                if _defer(sink, run_id=rid, arm=arm, now=now, verdict=verdict):
                    continue
                executor.execute(verdict, now=now)
                if cs.closed:
                    break
    return RunResult(arm=arm, seed=seed, run_id=rid,
                     metrics=accumulate(sink.records(), arm, seed),
                     records=sink.records())


def _to_fixed_point(gate: Gate, proposal, event, customer, history, now):
    """MODIFY is a COMPLETE replacement, never a patch, and policy is re-applied to a
    fixed point with an iteration cap of 2.

    Without this a window MODIFY can land inside a cooldown and the system violates
    its own policy while reporting success -- the most likely real safety hole in the
    finished system. Session 2 adds the ALLOW-stability test that proves it closed.
    """
    verdict = gate.evaluate(proposal, event, customer, history, now)
    for _ in range(MODIFY_ITERATION_CAP):
        if verdict.modified_proposal is None:
            return verdict
        again = gate.evaluate(verdict.modified_proposal, event, customer, history, now)
        if again.modified_proposal is None or \
                again.modified_proposal == verdict.modified_proposal:
            return again
        verdict = again
    return verdict
