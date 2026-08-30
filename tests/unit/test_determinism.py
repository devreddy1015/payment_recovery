"""A repo whose headline claim is determinism has to prove it.

Two runs at the same seed produce an IDENTICAL canonical projection. Canonical, not
byte-equal: `wall_ts` is excluded from every hash and every comparison, and a resumed
log legitimately contains a crash marker. The projection is sorted idempotency keys
plus per-customer contact counts plus recovered paise -- the three things a customer
would notice.
"""

from __future__ import annotations

import pytest

from src.core.enums import Arm, Outcome, RecordType
from src.harness import arms as arm_registry
from src.harness.runner import run, world_for

ARMS = (Arm.A, Arm.B)


def canonical(result) -> tuple:
    keys, contacts, recovered = [], {}, 0
    for rec in result.records:
        p = rec.payload
        if rec.record_type is RecordType.EXECUTION:
            keys.append(p["idempotency_key"])
            if p.get("is_contact"):
                contacts[rec.customer_id] = contacts.get(rec.customer_id, 0) + 1
        elif rec.record_type is RecordType.OUTCOME and p.get("outcome") == Outcome.RECOVERED.value:
            recovered += int(p.get("recovered_paise", 0))
    return tuple(sorted(keys)), tuple(sorted(contacts.items())), recovered


@pytest.mark.parametrize("arm", ARMS)
def test_two_runs_at_the_same_seed_are_identical(arm):
    a = run(arm, arm_registry.build(arm), 11)
    b = run(arm, arm_registry.build(arm), 11)
    assert canonical(a) == canonical(b)


@pytest.mark.parametrize("arm", ARMS)
def test_different_seeds_give_different_worlds(arm):
    """A determinism test that passes because the system ignores its seed proves
    nothing. This is the other half."""
    a = run(arm, arm_registry.build(arm), 11)
    b = run(arm, arm_registry.build(arm), 12)
    assert canonical(a) != canonical(b)


def test_ground_truth_is_a_function_of_the_seed_alone():
    """The basis of the PAIRED comparison: Arm A and Arm B must face the same
    customer, with the same true cause, on the same day, who would have self-healed
    on the same day had nobody touched them."""
    a, b = world_for(5), world_for(5)
    fa = [(c.day, c.event.event_id, c.truth.true_reason, c.truth.organic_recovery_day)
          for c in a.cases]
    fb = [(c.day, c.event.event_id, c.truth.true_reason, c.truth.organic_recovery_day)
          for c in b.cases]
    assert fa == fb


def test_the_arms_see_the_same_world():
    spec = world_for(5)
    a = run(Arm.A, arm_registry.build(Arm.A), 5, spec=spec)
    b = run(Arm.B, arm_registry.build(Arm.B), 5, spec=spec)
    events_a = sorted(r.event_id for r in a.records
                      if r.record_type is RecordType.EVENT_OBSERVED)
    events_b = sorted(r.event_id for r in b.records
                      if r.record_type is RecordType.EVENT_OBSERVED)
    assert events_a == events_b


def test_arm_a_takes_no_action_at_all():
    """Arm A is the counterfactual. If it ever executes anything, every lift number
    in the repo is measuring the wrong thing."""
    r = run(Arm.A, arm_registry.build(Arm.A), 5)
    assert not [x for x in r.records if x.record_type is RecordType.EXECUTION]
    assert r.metrics.pooled.contacts == 0 and r.metrics.pooled.debits == 0
    assert r.metrics.pooled.recovered_count > 0, "organic recovery must still happen"
