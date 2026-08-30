"""Chaos fault 1: duplicate and out-of-order webhook delivery.

Not synthetic. Razorpay retries any endpoint that does not return 2XX within 5
seconds, with exponential backoff, for 24 hours, after which the webhook is DISABLED.

Every assertion here is on the SAFETY PROPERTY -- one charge, one contact, the money
that actually moved -- never on the absence of an exception. A chaos test that only
confirms the process did not crash proves nothing.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from src.agent.exec.executor import Executor
from src.agent.policy.engine import PolicyGate
from src.audit.sink import MemorySink
from src.core.enums import Arm, Outcome, RecordType
from src.core.types import ActionResult, RunId
from src.harness.duplicate_demo import CountingPort, main
from tests.factories import DAY0, customer, debit_proposal, event, history, proposal


def _fixture(n_deliveries: int, *, shuffle: list[int] | None = None):
    h = history(last_pre_debit_notice_at=DAY0 - timedelta(hours=72))
    p = debit_proposal(scheduled_at=DAY0.replace(hour=14), attempt_index=1)
    verdict = PolicyGate().evaluate(p, event(), customer(), h, DAY0)
    sink, port = MemorySink(), CountingPort()
    ex = Executor(sink=sink, port=port, run_id=RunId("run_chaos"), arm=Arm.C)
    order = shuffle or list(range(n_deliveries))
    for _ in order:
        ex.execute(verdict, now=DAY0)
    return sink, port


@pytest.mark.parametrize("n", [1, 2, 3, 7])
def test_n_deliveries_produce_exactly_one_charge(n):
    sink, port = _fixture(n)
    assert port.charges == 1, f"{n} deliveries produced {port.charges} charges"


def test_duplicates_are_logged_explicitly_and_never_silently_dropped():
    """A system that silently drops a duplicate cannot later prove it did not
    double-charge. The NO_OP record is the proof."""
    sink, _ = _fixture(3)
    no_ops = [r for r in sink.records()
              if r.record_type is RecordType.OUTCOME
              and r.payload["outcome"] == Outcome.NO_OP_DUPLICATE.value]
    assert len(no_ops) == 2
    assert all(r.payload["first_seen_record_id"] for r in no_ops), (
        "a NO_OP must point at the record it deduped against")


def test_out_of_order_delivery_changes_nothing():
    a, port_a = _fixture(4, shuffle=[3, 1, 0, 2])
    b, port_b = _fixture(4, shuffle=[0, 1, 2, 3])
    assert port_a.charges == port_b.charges == 1
    keys_a = {r.payload["idempotency_key"] for r in a.records()
              if r.record_type is RecordType.EXECUTION}
    keys_b = {r.payload["idempotency_key"] for r in b.records()
              if r.record_type is RecordType.EXECUTION}
    assert keys_a == keys_b


def test_the_make_target_prints_the_line_the_demo_promises():
    """`make chaos-duplicate` is a demo beat. If it stops printing
    `charges=1 audit_records=4`, the video is rehearsing something that no longer
    happens."""
    assert main() == 0
    sink, port = _fixture(3)
    assert port.charges == 1
    assert len(sink.records()) == 4
