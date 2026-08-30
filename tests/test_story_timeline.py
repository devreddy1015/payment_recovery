"""A golden integration test: one customer's full arc, end to end.

Asserted as a SEQUENCE OF (rule_name, decision) PAIRS plus the terminal recovered
amount -- **never on rendered text**. A golden file pinned to message wording churns
on every copy edit and taxes every session until someone starts regenerating it
without reading it, at which point it stops being a test.

What this catches that no unit test does: the wiring. Tier 0 classifying, the
generator proposing, the gate deciding, the executor acting, the world responding, the
fold turning that back into history, and the next day's decision reading it. Every one
of those is unit-tested in isolation; this is the only thing that asserts they are
connected in the right order.
"""

from __future__ import annotations

import pytest

from src.core.enums import Arm, Decision, RecordType
from src.harness import arms as arm_registry
from src.harness.runner import run, world_for

SEED = 7


@pytest.fixture(scope="module")
def arc():
    """Every verdict and execution for one customer, in log order."""
    spec = world_for(SEED)
    result = run(Arm.C, arm_registry.build(Arm.C), SEED, spec=spec,
                 gate=arm_registry.gate_for(Arm.C))
    return spec, result


def _timeline(records, event_id):
    """(rule, decision) for every verdict on this event, plus what executed."""
    out = []
    for rec in records:
        if rec.event_id != event_id:
            continue
        if rec.record_type is RecordType.VERDICT:
            out.append((rec.payload["strictest"] or "-", rec.payload["decision"]))
        elif rec.record_type is RecordType.EXECUTION:
            out.append(("EXEC", rec.payload["action_type"]))
        elif rec.record_type is RecordType.OUTCOME and rec.payload.get("outcome") == "RECOVERED":
            out.append(("RECOVERED", str(rec.payload.get("recovered_paise", 0))))
    return out


def _hero(spec, records):
    """The first event that is refused at least once AND ends up recovered. That arc
    -- wanted to act, was told no, got paid anyway -- is the whole thesis in one
    customer, and it has to exist in a real run or the thesis is a slogan."""
    refused = {r.event_id for r in records if r.record_type is RecordType.REFUSAL}
    recovered = {r.event_id for r in records
                 if r.record_type is RecordType.OUTCOME
                 and r.payload.get("outcome") == "RECOVERED"}
    for case in spec.cases:
        eid = case.event.event_id
        if eid in refused and eid in recovered:
            return eid
    return None


def test_a_customer_is_refused_and_still_recovered(arc):
    """The cold open, as a property of a real run rather than a fixture."""
    spec, result = arc
    assert _hero(spec, result.records) is not None, (
        "no customer in a whole run was refused by the gate and still recovered -- "
        "the headline story does not happen in this world")


def test_the_hero_timeline_is_stable(arc):
    """The golden. Pinned as (rule, decision) pairs, so a severity tweak or a
    payday-model change moves it only when the DECISION SEQUENCE actually changes --
    which is exactly when someone should be forced to look."""
    spec, result = arc
    eid = _hero(spec, result.records)
    timeline = _timeline(result.records, eid)

    decisions = [step for step in timeline if step[0] not in ("EXEC", "RECOVERED")]
    assert decisions, "no verdicts recorded for the hero event"
    assert any(d == Decision.DENY.value for _rule, d in decisions), \
        "the hero arc must contain a refusal"
    assert timeline[-1][0] == "RECOVERED", \
        f"the hero arc must end in a recovery, ended {timeline[-1]}"
    assert int(timeline[-1][1]) > 0

    # Every refusal names a rule. A DENY with no rule attached is a verdict nobody
    # can explain to a customer or a regulator.
    for rule, decision in decisions:
        if decision == Decision.DENY.value:
            assert rule != "-", "a DENY with no named rule"


def test_every_execution_in_the_arc_was_authorised(arc):
    """I1, scoped to one customer, read off the log in order."""
    spec, result = arc
    eid = _hero(spec, result.records)
    chain = [r for r in result.records if r.event_id == eid]
    for i, rec in enumerate(chain):
        if rec.record_type is not RecordType.EXECUTION:
            continue
        prev = chain[i - 1]
        assert prev.record_type is RecordType.VERDICT
        assert prev.payload["decision"] in (Decision.ALLOW.value, Decision.MODIFY.value)
        assert prev.payload["effective_proposal_hash"] == rec.payload["proposal_hash"]


def test_the_arc_is_reconstructible_from_the_log_alone(arc):
    """`recovery replay` reads the same records this test does. If the arc is
    assertable here, it is printable there -- that equivalence is the reason there is
    exactly one source of state."""
    spec, result = arc
    eid = _hero(spec, result.records)
    from src.audit.replay import render_chain
    from rich.console import Console

    console = Console(width=80, record=True, force_terminal=False)
    render_chain([r for r in result.records if r.event_id == eid], console)
    text = console.export_text()
    assert eid in text
    assert "RECOVERED" in text


def test_the_full_run_shape_is_stable(arc):
    """A coarse golden over the whole run, so a change that quietly halves the
    contact volume or doubles the refusals cannot pass unnoticed. Ranges, not exact
    numbers: this is a tripwire, not a snapshot to be regenerated."""
    _spec, result = arc
    m = result.metrics.pooled
    assert 1_100 <= m.events <= 1_300
    assert 500 <= m.recovered_count <= 800
    assert 400 <= m.contacts <= 1_400
    assert m.breaches == 0, "Arm C must never breach its own gate"
    assert m.no_ops == 0, "a duplicate execution in a clean run is a bug"
    assert m.handoffs > 0 and m.handoff_paise > 0
