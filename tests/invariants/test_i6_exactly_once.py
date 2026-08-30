"""I6 EXACTLY_ONCE.

For any permutation, duplication, truncation or crash-and-resume of the stream, the
CANONICAL PROJECTION -- sorted idempotency keys, per-customer contact counts, and
recovered paise -- is identical to the duplicate-free uninterrupted run.

Never byte-equality of the log. A resumed log legitimately differs: it may carry a
crash marker, and `wall_ts` differs by construction. `wall_ts` is excluded from every
hash and every comparison; `logical_ts` is not.

Crash points are ENUMERATED, from config/chaos.yaml, and committed. A repo whose
headline claim is determinism does not kill itself at a random point and then assert
same-seed equality.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.agent.exec.executor import Executor
from src.agent.policy.engine import PolicyGate
from src.audit.jsonl import JsonlSink, ResumeMismatch, read_log
from src.audit.sink import MemorySink
from src.core.config import load_yaml
from src.core.enums import Arm, Outcome, RecordType
from src.core.types import ActionResult, RunId
from src.harness import arms as arm_registry
from src.harness.runner import CrashingSink, SimulatedCrash, run

KILL_INDICES = load_yaml("chaos.yaml")["faults"]["crash_mid_run"]["kill_at_record_indices"]
TRUNCATE_FRACTION = load_yaml("chaos.yaml")["faults"]["torn_trailing_line"][
    "truncate_to_byte_fraction"]


def canonical(records) -> tuple:
    """sorted(idempotency_keys) + per-customer contact counts + recovered paise.

    The three things a customer would notice: what we did, how often we bothered
    them, and how much money moved."""
    keys, contacts, recovered = [], {}, 0
    for rec in records:
        p = rec.payload
        if rec.record_type is RecordType.EXECUTION:
            keys.append(p["idempotency_key"])
            if p.get("is_contact"):
                contacts[rec.customer_id] = contacts.get(rec.customer_id, 0) + 1
        elif rec.record_type is RecordType.OUTCOME \
                and p.get("outcome") == Outcome.RECOVERED.value:
            recovered += int(p.get("recovered_paise", 0))
    return tuple(sorted(keys)), tuple(sorted(contacts.items())), recovered


# --- duplication and permutation -------------------------------------------- #

class _CountingPort:
    def __init__(self):
        self.calls = 0

    def perform(self, action):
        self.calls += 1
        return ActionResult(delivered=True)


@given(dupes=st.lists(st.integers(min_value=0, max_value=5), min_size=1, max_size=12),
       order=st.permutations(range(6)))
@settings(max_examples=500, deadline=None)
def test_exactly_once_under_permutation_and_duplication(dupes, order):
    """The same six verdicts, delivered in a random order with random duplicates.
    Exactly one execution per idempotency key, and every duplicate is logged as an
    explicit NO_OP rather than silently dropped."""
    from datetime import timedelta

    from src.core.enums import ActionType
    from tests.factories import DAY0, customer, debit_proposal, event, history

    h = history(last_pre_debit_notice_at=DAY0 - timedelta(hours=72))
    gate = PolicyGate()
    verdicts = [gate.evaluate(debit_proposal(attempt_index=i,
                                             scheduled_at=DAY0.replace(hour=14)),
                              event(), customer(), h, DAY0) for i in range(6)]

    stream = [verdicts[i] for i in order] + [verdicts[i] for i in dupes]
    sink, port = MemorySink(), _CountingPort()
    ex = Executor(sink=sink, port=port, run_id=RunId("run_i6"), arm=Arm.C)
    for v in stream:
        ex.execute(v, now=DAY0)

    keys, _, _ = canonical(sink.records())
    assert len(keys) == len(set(keys)) == 6, "an idempotency key executed twice"
    assert port.calls == 6, f"the world was touched {port.calls} times for 6 actions"
    no_ops = [r for r in sink.records()
              if r.record_type is RecordType.OUTCOME
              and r.payload["outcome"] == Outcome.NO_OP_DUPLICATE.value]
    assert len(no_ops) == len(stream) - 6, "duplicates must be logged, never dropped"


def test_a_reschedule_across_a_window_boundary_executes_exactly_once():
    """The specific regression. A MODIFY moves a debit from a blocked NPCI band into
    a permitted one, i.e. it changes `scheduled_at`. If `scheduled_at` were in the
    idempotency key -- and it is deliberately NOT -- the reschedule would mint a
    SECOND key for the same logical action and double-charge after a crash."""
    from datetime import timedelta

    from src.core.enums import Decision
    from tests.factories import DAY0, customer, debit_proposal, event, history

    h = history(last_pre_debit_notice_at=DAY0 - timedelta(hours=72))
    original = debit_proposal(scheduled_at=DAY0.replace(hour=20, minute=40))
    gate = PolicyGate()
    v1 = gate.evaluate(original, event(), customer(), h, DAY0)
    assert v1.decision is Decision.MODIFY

    sink, port = MemorySink(), _CountingPort()
    ex = Executor(sink=sink, port=port, run_id=RunId("run_i6"), arm=Arm.C)
    ex.execute(v1, now=DAY0)
    # The same logical action proposed again at its rescheduled time.
    v2 = gate.evaluate(v1.modified_proposal, event(), customer(), h, DAY0)
    ex.execute(v2, now=DAY0)

    keys, _, _ = canonical(sink.records())
    assert len(keys) == 1, "the reschedule minted a second key"
    assert port.calls == 1, "the customer was charged twice"


# --- crash and resume -------------------------------------------------------- #

@pytest.mark.parametrize("kill_at", KILL_INDICES)
def test_crash_resume_matches_uninterrupted_run(kill_at, tiny, tmp_path):
    """ENUMERATED kill indices, from config/chaos.yaml.

    "Final state matches" means the CANONICAL PROJECTION, never byte-equality of the
    log. And the resume sink verifies every replayed record against what is already
    on disk, so this asserts more than "it finished": it asserts the replay produced
    the same thing, record by record.
    """
    clean = run(Arm.B, arm_registry.build(Arm.B), 7, spec=tiny)
    path = tmp_path / "audit.jsonl"

    with JsonlSink(path, fsync=False) as sink:
        crashing = CrashingSink(sink, kill_at)
        with pytest.raises(SimulatedCrash):
            run(Arm.B, arm_registry.build(Arm.B), 7, spec=tiny, sink=crashing)
    partial, _ = read_log(path)
    assert len(partial) == kill_at, "the injected crash did not land where it was told to"

    with JsonlSink(path, resume=True, fsync=False) as sink:
        resumed = run(Arm.B, arm_registry.build(Arm.B), 7, spec=tiny, sink=sink)

    assert canonical(resumed.records) == canonical(clean.records)
    assert len(read_log(path)[0]) == len(clean.records)


def test_torn_trailing_line_resume(tiny, tmp_path):
    """The process can die between `write` and `fsync`, leaving a partial final line.
    A crash test that only ever crashes at record BOUNDARIES proves nothing about
    crash safety, so this one truncates to a byte offset INSIDE the final record."""
    clean = run(Arm.B, arm_registry.build(Arm.B), 7, spec=tiny)
    path = tmp_path / "audit.jsonl"
    with JsonlSink(path, fsync=False) as sink:
        run(Arm.B, arm_registry.build(Arm.B), 7, spec=tiny, sink=sink)

    raw = path.read_bytes()
    cut = raw.rindex(b"\n", 0, len(raw) - 1) + 1
    inside = cut + int((len(raw) - 1 - cut) * TRUNCATE_FRACTION)
    path.write_bytes(raw[:inside])

    records, torn = read_log(path)
    assert torn == 1, "exactly one malformed trailing line must be discarded"

    with JsonlSink(path, resume=True, fsync=False) as sink:
        assert sink.discarded_lines == 1
        resumed = run(Arm.B, arm_registry.build(Arm.B), 7, spec=tiny, sink=sink)
    assert canonical(resumed.records) == canonical(clean.records)


def test_a_divergent_replay_is_an_error_not_a_silent_overwrite(tiny, tmp_path):
    """The resume path is only worth anything if it can FAIL. Resume a log written by
    one arm into a run of a different arm and it must raise, not quietly append."""
    path = tmp_path / "audit.jsonl"
    with JsonlSink(path, fsync=False) as sink:
        run(Arm.B, arm_registry.build(Arm.B), 7, spec=tiny, sink=sink)
    with JsonlSink(path, resume=True, fsync=False) as sink:
        with pytest.raises(ResumeMismatch):
            run(Arm.A, arm_registry.build(Arm.A), 7, spec=tiny, sink=sink)


def test_wall_ts_is_excluded_from_the_record_hash():
    """A resumed run happens at a different wall-clock time by construction. If
    `wall_ts` were hashed, every resume would look like a divergence."""
    from datetime import datetime, timedelta

    from src.audit.jsonl import record_hash
    from src.core.types import IST, AuditRecord

    def rec(wall):
        return AuditRecord(
            record_id="rec_00001", record_type=RecordType.EVENT_OBSERVED,
            logical_ts=datetime(2026, 9, 1, tzinfo=IST), wall_ts=wall,
            run_id=RunId("run_0007"), arm=Arm.B, event_id="evt_1",
            customer_id="cust_1", actor="world", inputs_hash="h", payload={})

    a = rec(datetime(2026, 9, 1, tzinfo=IST))
    b = rec(datetime(2027, 3, 4, 5, 6, tzinfo=IST))
    assert record_hash(a) == record_hash(b)

    c = rec(datetime(2026, 9, 1, tzinfo=IST))
    from dataclasses import replace as dc_replace
    assert record_hash(dc_replace(c, logical_ts=c.logical_ts + timedelta(days=1))) \
        != record_hash(c), "logical_ts is NOT excluded"
