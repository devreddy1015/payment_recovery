"""A reduced world for the crash and permutation tests.

The full batch is 400 customers x 45 days. Running it once per enumerated kill index
would make the invariant suite take minutes, and a slow invariant suite is one that
gets run less often. The reduction is a SLICE of the real world -- the same generator,
the same ground truth, the same envelopes -- not a different one.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from src.harness.runner import world_for
from src.sim.spec import WorldSpec


def small_world(seed: int, customers: int = 60, days: int = 24) -> WorldSpec:
    full = world_for(seed)
    keep = sorted(full.customers)[:customers]
    keep_set = set(keep)
    cases = tuple(c for c in full.cases
                  if c.event.customer_id in keep_set and c.day < days)
    return WorldSpec(
        seed=full.seed, start=full.start, horizon_days=days,
        customers={k: full.customers[k] for k in keep},
        cases=cases, downtimes=full.downtimes, case_open_days=full.case_open_days)


@pytest.fixture(scope="session")
def tiny():
    """Sized so that EVERY enumerated kill index in config/chaos.yaml lands inside
    the run. A crash test whose kill point falls off the end of the log is a test
    that silently stopped testing anything."""
    from src.core.config import load_yaml
    spec = small_world(7)
    assert max(load_yaml("chaos.yaml")["faults"]["crash_mid_run"]
               ["kill_at_record_indices"]) < 800
    return spec
