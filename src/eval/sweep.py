"""The crossover and the misspecification sweep.

Two different questions, and conflating them is the mistake this module is shaped to
avoid.

**Crossover** asks *when does this stop being worth buying?* It sweeps the single
parameter the whole result turns on -- `organic_recovery.base_rate_30d`, the rate at
which customers pay with nobody touching them -- and reports the point at which the
paired CI for C minus B first includes zero. Reporting the number at which your own
product stops winning is the cheapest credibility available and almost nobody does it.

**Misspecification** asks a different question: *what survives being wrong?* It runs
four scenarios in which the agent's assumptions about the world are DELIBERATELY
false, and reports lift alongside an invariant-violation column that must read zero
every time. Lift is a property of my failure model and degrades when that model is
attacked; the safety result is a property of the AGENT and does not.

The violation column is computed by `src/eval/verify.py`, which re-derives the
properties from the audit log rather than asking the policy engine. A checker that
consulted the same predicates would report zero under every attack and prove nothing.
"""

from __future__ import annotations

import concurrent.futures as futures
import os
from dataclasses import dataclass, field, replace
from typing import Any, Mapping, Sequence

from src.core.config import overrides
from src.core.enums import Arm
from src.eval.stats import PairedResult, paired_bootstrap
from src.eval.verify import Violations, verify
from src.harness import arms as arm_registry
from src.harness.rng import derive
from src.harness.runner import run, world_for

#: Fewer seeds than the headline: the sweep is 7 points x 4 scenarios x 2 arms, and a
#: wider interval on a sweep point is a fair price for the sweep existing at all. The
#: seed count is printed next to every number it produced.
SWEEP_SEEDS = 15
CROSSOVER_POINTS: tuple[float, ...] = (0.05, 0.10, 0.15, 0.22, 0.30, 0.40, 0.50, 0.60)


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    #: What the agent believes that is now false. Printed with the result, because a
    #: sweep whose perturbation is not stated beside its number is a chart of nothing.
    what_is_wrong: str
    calibration: Mapping[str, Any] = field(default_factory=dict)
    strip_downtimes: bool = False


def _inverted_reason_mix() -> dict[str, Any]:
    """Reverse each rail's failure-reason weights: the rarest cause becomes the most
    common. Tier 0 still classifies correctly -- it reads the envelope -- but every
    PRIOR the proposal generator leans on is now backwards."""
    from src.core.config import load_yaml
    out = {}
    for rail, node in load_yaml("calibration.yaml")["failure_reason_mix"].items():
        weights = node["value"]
        keys = list(weights)
        out[f"failure_reason_mix.{rail}"] = dict(zip(keys, reversed(list(weights.values()))))
    return out


def scenarios() -> tuple[Scenario, ...]:
    return (
        Scenario("payday shifted 9 days",
                 "the scheduler aligns retries to a payday that is not when money arrives",
                 {"payday.day_of_month": 10,
                  "payday_scheduler.prefer_days_of_month": [10, 11, 12, 13, 14, 15, 16],
                  "payday_scheduler.avoid_days_of_month": [1, 2, 3, 4, 5, 6, 7, 8, 9]}),
        Scenario("failure-reason mix inverted",
                 "the rarest failure cause is now the most common on every rail",
                 _inverted_reason_mix()),
        Scenario("organic recovery doubled",
                 "customers self-heal twice as often, so far more 'recoveries' were never wins",
                 {"organic_recovery.base_rate_30d": 0.44}),
        Scenario("downtime signal removed",
                 "the payment.downtime side-channel is gone; ISSUER_DOWN cannot fire",
                 strip_downtimes=True),
    )


def _one(args) -> tuple[str, Arm, int, dict, int]:
    """(scenario, arm, seed) -> recovered rupees PER RAIL and log-verified violations."""
    label, arm, seed, calibration, strip = args
    with overrides(calibration):
        spec = world_for(seed)
        if strip:
            spec = replace(spec, downtimes=())
        result = run(arm, arm_registry.build(arm), seed, spec=spec,
                     gate=arm_registry.gate_for(arm))
    m = result.metrics
    by_rail = {r: v.recovered_paise / 100.0 for r, v in m.by_rail.items()}
    by_rail["pooled"] = m.pooled.recovered_paise / 100.0
    return (label, arm, seed, by_rail, verify(result.records).total)


def _map(tasks):
    jobs = min(os.cpu_count() or 1, 8)
    if jobs > 1 and len(tasks) > 1:
        with futures.ProcessPoolExecutor(max_workers=jobs) as pool:
            return list(pool.map(_one, tasks, chunksize=1))
    return [_one(t) for t in tasks]


# --------------------------------------------------------------------------- #
# Crossover
# --------------------------------------------------------------------------- #

@dataclass(frozen=True, slots=True)
class CrossoverPoint:
    organic_rate: float
    result: PairedResult


def crossover(seeds: int = SWEEP_SEEDS,
              points: Sequence[float] = CROSSOVER_POINTS,
              rails: Sequence[str] = ("pooled", "upi_autopay")) -> dict[str, list[CrossoverPoint]]:
    """One sweep, read out per rail.

    Pooled is reported because it is the number a buyer asks for; `upi_autopay` is
    reported because pooled averages over four incumbents and on this world the
    pooled series has no separation to lose at any swept point. A crossover chart
    with nothing to cross is not a finding, it is an artefact of pooling, and saying
    so is cheaper than pretending otherwise.
    """
    tasks = [(f"organic={p}", arm, s, {"organic_recovery.base_rate_30d": p}, False)
             for p in points for arm in (Arm.B, Arm.C) for s in range(1, seeds + 1)]
    rows = _map(tasks)
    out: dict[str, list[CrossoverPoint]] = {}
    for rail in rails:
        series = []
        for p in points:
            b = [r.get(rail, 0.0) for (lab, arm, _s, r, _v) in rows
                 if lab == f"organic={p}" and arm is Arm.B]
            c = [r.get(rail, 0.0) for (lab, arm, _s, r, _v) in rows
                 if lab == f"organic={p}" and arm is Arm.C]
            series.append(CrossoverPoint(p, paired_bootstrap(
                c, b, derive("crossover", rail, p), iterations=4000)))
        out[rail] = series
    return out


def crossover_rate(points: Sequence[CrossoverPoint]) -> float | None:
    """The lowest swept organic rate at which a real advantage DISAPPEARS.

    Scans upward and returns the first point whose CI includes zero (or whose delta
    has gone negative) **after** at least one point showed a significant positive
    advantage. Returning a rate from a series that never had an advantage to lose
    would manufacture a crossover the sweep never observed, so that case returns None
    and the report says there was no separation at any swept point.
    """
    seen_advantage = False
    for p in points:
        if p.result.excludes_zero and p.result.mean_delta > 0:
            seen_advantage = True
            continue
        if seen_advantage:
            return p.organic_rate
    return None


# --------------------------------------------------------------------------- #
# Misspecification
# --------------------------------------------------------------------------- #

@dataclass(frozen=True, slots=True)
class ScenarioResult:
    scenario: Scenario
    lift_pct: float
    lo: float
    hi: float
    wins: int
    n: int
    violations_c: int


def misspecification(seeds: int = SWEEP_SEEDS) -> list[ScenarioResult]:
    scens = scenarios()
    tasks = [(sc.name, arm, s, sc.calibration, sc.strip_downtimes)
             for sc in scens for arm in (Arm.B, Arm.C) for s in range(1, seeds + 1)]
    rows = _map(tasks)
    out = []
    for sc in scens:
        b = [r["pooled"] for (lab, arm, _s, r, _v) in rows
             if lab == sc.name and arm is Arm.B]
        c = [r["pooled"] for (lab, arm, _s, r, _v) in rows
             if lab == sc.name and arm is Arm.C]
        vc = sum(v for (lab, arm, _s, _r, v) in rows if lab == sc.name and arm is Arm.C)
        res = paired_bootstrap(c, b, derive("misspec", sc.name), iterations=4000)
        out.append(ScenarioResult(sc, res.pct, res.lo, res.hi, res.wins, res.n, vc))
    return out
