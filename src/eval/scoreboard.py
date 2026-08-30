"""`make eval` -- the rupee table, per arm AND per rail.

Pooling the rails would hide the whole result. Razorpay's own behaviour is different
on every rail: cards get four attempts, eMandate is holiday-shifted and waits for the
last outcome, and UPI AutoPay with a notification object on the order gets nothing at
all. A single averaged lift number would be an average over four different incumbents.
"""

from __future__ import annotations

import concurrent.futures as futures
import os
import time
from dataclasses import dataclass
from typing import Sequence

from rich import box
from rich.console import Console
from rich.table import Table

from src.core.config import load_yaml
from src.core.enums import Arm, PaymentMethod
from src.core.types import Money, rupees_short
from src.harness import arms as arm_registry
from src.harness.metrics import ArmMetrics, RailMetrics
from src.harness.runner import run, world_for

#: What Arm B actually does on each rail, printed under the axis label so the
#: incumbent can never be mistaken for a strawman.
ARM_B_BEHAVIOUR = {
    "upi_autopay": "ZERO platform retries -- notification object on the order",
    "card_subscription": "4 attempts T+0..T+3 then halted, + email and SMS",
    "emandate": "holiday-shifted, next retry gated on previous outcome",
    "payment_link": "<= 3 reminders, only 11:00-12:00 and 15:00-17:00",
}

ARM_LABEL = {
    Arm.A: "A  no intervention (control)",
    Arm.B: "B  Razorpay default (per rail)",
    Arm.B_PRIME: "B' volume-matched",
    Arm.C: "C  Control Arm",
    Arm.D: "D  gate removed",
}


@dataclass(frozen=True, slots=True)
class Aggregate:
    arm: Arm
    seeds: int
    pooled: RailMetrics
    by_rail: dict[str, RailMetrics]


def _add(into: RailMetrics, m: RailMetrics) -> None:
    for f in RailMetrics.__slots__:
        setattr(into, f, getattr(into, f) + getattr(m, f))


def _one(args: tuple[Arm, int]) -> ArmMetrics:
    arm, seed = args
    return run(arm, arm_registry.build(arm), seed, spec=world_for(seed)).metrics


def collect(arms: Sequence[Arm], seeds: int, jobs: int = 0) -> list[Aggregate]:
    tasks = [(a, s) for a in arms for s in range(1, seeds + 1)]
    jobs = jobs or min(os.cpu_count() or 1, 8)
    if jobs > 1 and len(tasks) > 1:
        with futures.ProcessPoolExecutor(max_workers=jobs) as pool:
            results = list(pool.map(_one, tasks, chunksize=1))
    else:
        results = [_one(t) for t in tasks]

    out: list[Aggregate] = []
    for arm in arms:
        pooled, by_rail = RailMetrics(), {}
        for (a, _s), m in zip(tasks, results):
            if a is not arm:
                continue
            _add(pooled, m.pooled)
            for rail, rm in m.by_rail.items():
                _add(by_rail.setdefault(rail, RailMetrics()), rm)
        out.append(Aggregate(arm=arm, seeds=seeds, pooled=pooled, by_rail=by_rail))
    return out


def _per_seed(v: float, seeds: int) -> float:
    return v / seeds if seeds else 0.0


def _rs(v: float, seeds: int) -> str:
    """Whole rupees. A mean over seeds has a meaningless paise fraction, and three
    characters of it is the difference between the table fitting 80 columns and not."""
    return rupees_short(Money(int(round(_per_seed(v, seeds) / 100.0)) * 100))


def render(aggs: Sequence[Aggregate], seeds: int, elapsed: float,
           console: Console | None = None) -> None:
    console = console or Console(width=100)
    sim = load_yaml("simulator.yaml")
    console.print(
        f"\n[bold]RECOVERED, PER ARM[/]   {seeds} seeds x {sim['population']} customers "
        f"x {sim['horizon_days']} days   [dim](mean per seed)[/]\n")

    t = Table(box=box.SIMPLE_HEAVY, show_lines=False)
    t.add_column("arm", style="bold", no_wrap=True)
    for col in ("events", "rec n", "recovered", "cts/rec", "spend", "breaches"):
        t.add_column(col, justify="right", no_wrap=True)
    for a in aggs:
        p = a.pooled
        t.add_row(
            ARM_LABEL.get(a.arm, a.arm.value),
            f"{_per_seed(p.events, seeds):,.0f}",
            f"{_per_seed(p.recovered_count, seeds):,.0f}",
            _rs(p.recovered_paise, seeds),
            f"{p.contacts_per_recovery:.2f}",
            _rs(p.spend_paise, seeds),
            f"{p.breaches}" if p.breaches else "[green]0[/]",
        )
    console.print(t)

    r = Table(box=box.SIMPLE, show_lines=False,
              title="PER RAIL -- Arm B is a different incumbent on each one",
              title_style="bold", title_justify="left")
    r.add_column("rail", style="bold", no_wrap=True, width=19)
    r.add_column("arm", no_wrap=True, width=3)
    r.add_column("events", justify="right", no_wrap=True, width=7)
    r.add_column("rec n", justify="right", no_wrap=True, width=6)
    r.add_column("rate", justify="right", no_wrap=True, width=5)
    r.add_column("recovered", justify="right", no_wrap=True, width=13)
    r.add_column("cts/rec", justify="right", no_wrap=True, width=7)

    for rail in sorted({k for a in aggs for k in a.by_rail}):
        for i, a in enumerate(aggs):
            m = a.by_rail.get(rail, RailMetrics())
            r.add_row(
                rail if i == 0 else "",
                a.arm.value,
                f"{_per_seed(m.events, seeds):,.0f}",
                f"{_per_seed(m.recovered_count, seeds):,.0f}",
                f"{m.recovery_rate:.2f}",
                _rs(m.recovered_paise, seeds),
                f"{m.contacts_per_recovery:.2f}",
            )
        r.add_section()
    console.print(r)

    # Arm B's behaviour, named per rail. The incumbent can never be mistaken for a
    # strawman by someone reading the chart alone -- which is the point of Arm B.
    console.print("  [bold]what Arm B actually does[/]")
    for rail in sorted({k for a in aggs for k in a.by_rail}):
        console.print(f"    [bold]{rail:<19s}[/] [dim]{ARM_B_BEHAVIOUR.get(rail, '')}[/]")
    console.print(
        f"  [dim]{len(aggs)} arms x {seeds} seeds in {elapsed:.1f}s  |  ground truth is a "
        f"function of the seed alone, so the arms are PAIRED  |  RECOVERY_LLM=replay[/]\n")


def run_eval(arms: Sequence[str], seeds: int, jobs: int = 0) -> int:
    parsed = [Arm[a.strip().upper().replace("'", "_PRIME")] for a in arms]
    t0 = time.time()
    aggs = collect(parsed, seeds, jobs=jobs)
    render(aggs, seeds, time.time() - t0)
    return 0
