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
        spec: WorldSpec | None = None, prefix: str = "run") -> RunResult:
    spec = spec or world_for(seed)
    gate = gate or NullPolicy()
    rid = make_run_id(prefix, seed)
    sink = MemorySink()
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
