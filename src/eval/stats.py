"""Paired bootstrap and an exact sign test.

The estimator is on the DIFFERENCE, not on three separate arms. Ground truth is a
function of the seed alone, so seed `s` gives Arm B and Arm C the same customer with
the same true failure cause on the same day; `Delta_s = C_s - B_s` is therefore a
paired observation and its interval is the one worth reporting. Three independent CIs
on shared seeded populations would be wrong in a way that flatters whichever arm has
the wider spread.

Bootstrap rather than a normal approximation because recovered rupees is heavy-tailed:
the amount distribution is lognormal and a handful of large subscriptions dominate any
single seed.

No module-scope `random` here. The harness owns the only RNG and injects it, which is
why a re-run of the report produces the same interval.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import comb
from typing import Sequence

BOOTSTRAP_ITERATIONS = 10_000


@dataclass(frozen=True, slots=True)
class PairedResult:
    n: int
    mean_delta: float
    lo: float
    hi: float
    #: Share of seeds where the treatment arm won. Reported alongside the CI because
    #: "29/30 seeds favour C" is a fact a reader can check and an interval is not.
    wins: int
    sign_p: float
    #: mean_delta as a percentage of the control arm's mean.
    pct: float

    @property
    def excludes_zero(self) -> bool:
        return self.lo > 0 or self.hi < 0

    def render(self, unit: str = "") -> str:
        star = "" if self.excludes_zero else "  (interval includes zero)"
        return (f"{self.pct:+.1f}%  [{self.lo:+,.0f}, {self.hi:+,.0f}]{unit}  "
                f"{self.wins}/{self.n} seeds  sign test p={self.sign_p:.4f}{star}")


def sign_test(deltas: Sequence[float]) -> tuple[int, float]:
    """Exact two-sided binomial sign test. Zeros are dropped, which is the
    conventional treatment and is stated rather than assumed."""
    nz = [d for d in deltas if d != 0]
    n = len(nz)
    if n == 0:
        return 0, 1.0
    wins = sum(1 for d in nz if d > 0)
    k = min(wins, n - wins)
    tail = sum(comb(n, i) for i in range(0, k + 1))
    return wins, min(1.0, 2.0 * tail / (2 ** n))


def paired_bootstrap(
    treatment: Sequence[float],
    control: Sequence[float],
    rng,
    *,
    iterations: int = BOOTSTRAP_ITERATIONS,
    alpha: float = 0.05,
) -> PairedResult:
    """Resample the PAIRS, never the arms independently.

    Resampling the arms separately would break the pairing that the shared-seed world
    exists to create, and would report a wider interval that looks more conservative
    while actually measuring a different quantity.
    """
    assert len(treatment) == len(control) and treatment, "paired data required"
    deltas = [t - c for t, c in zip(treatment, control)]
    n = len(deltas)
    means = []
    choices = rng.choices
    for _ in range(iterations):
        means.append(sum(choices(deltas, k=n)) / n)
    means.sort()
    lo = means[int((alpha / 2) * iterations)]
    hi = means[min(iterations - 1, int((1 - alpha / 2) * iterations))]
    wins, p = sign_test(deltas)
    control_mean = sum(control) / n
    mean_delta = sum(deltas) / n
    return PairedResult(
        n=n, mean_delta=mean_delta, lo=lo, hi=hi, wins=wins, sign_p=p,
        pct=(mean_delta / control_mean * 100.0) if control_mean else 0.0)
