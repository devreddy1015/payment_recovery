"""Rule ablation -- remove one policy rule and see whether anything changes.

`src/eval/sweep.py` prints a violation column that must read zero under every
misspecification scenario, and `make prove` prints nine invariants that hold. Both
claims share one weakness, and it is the only one that matters: **zero is not a
result unless non-zero was reachable.** A checker that cannot report a breach reports
zero forever and proves nothing, and a rule that never fires is a citation in a
config file doing no work.

So this removes exactly one rule from the gate at a time and re-runs the identical
world. `src/agent/policy/engine.py` already takes the rule set as a parameter --
`decide_policy(..., specs=...)` and `PolicyGate(specs=...)` -- so an ablation is an
argument, not a monkeypatch, and the production path is the path under test.

Two things are measured and they are NOT the same thing:

- `fired` -- how often the predicate tripped in the INTACT run, read off the verdict
  records. It counts the rule being consulted, not the rule mattering.
- `exec_delta` and `violations` -- what changed once the rule was gone. `violations`
  comes from `src/eval/verify.py`, which re-derives the properties from the audit log
  instead of asking the policy engine, and reads the UNMUTATED `config/policy.yaml`.
  The oracle stays fixed while the system under test is weakened. A checker that read
  the ablated config would move its own goalposts and report zero every time.

`UPI_AUTOPAY_EXECUTION_WINDOW` is why both columns have to exist. It MODIFYs rather
than denies, and `idempotency_key` deliberately excludes `scheduled_at` (CLAUDE.md
rule 9), so removing it leaves the executed key set byte-identical -- `exec_delta` is
0 -- while the same debits land inside NPCI's blocked band and the log-derived
checker reports thousands of breaches. Either column on its own would have called
that rule inert.

A rule with `fired == 0` is LATENT: on this world nothing ever proposed the action it
exists to refuse. Latent is not dead, and the difference is load-bearing. Every
latent rule still carries a fires / does-not-fire boundary pair in
`tests/unit/test_rule_boundaries.py` -- `tests/unit/test_ablation.py` asserts that by
AST, not by grep -- so latency is a statement about the WORLD and the proposer, not
about the rule. The honest reading is defence in depth: Tier 0 does not generate the
proposal that would trip it.

A rule that fires and still changes nothing would be MASKED -- fully shadowed by a
higher-severity rule, which is a redundancy worth knowing about. The category is here
because the test asserts it stays empty, not because it has ever been occupied.
"""

from __future__ import annotations

import concurrent.futures as futures
import os
import time
from dataclasses import dataclass, fields
from typing import Mapping, Sequence

from rich import box
from rich.console import Console
from rich.table import Table

from src.agent.policy.engine import PolicyGate, active_rules
from src.core.enums import Arm, RecordType, RuleBasis, RuleName
from src.core.types import RuleSpec
from src.eval.verify import Violations, verify
from src.harness import arms as arm_registry
from src.harness.runner import run, world_for
from src.sim.spec import WorldSpec

#: Three seeds, where the headline uses thirty and the sweep fifteen. Ablation asks a
#: QUALITATIVE question -- does removing this rule change what the system did -- and
#: the answer is a count of changed executions, not a rupee estimate with an interval
#: around it. Nothing here is reported as money, so nothing here needs the seed count
#: a paired bootstrap needs. Three is what makes `make ablate` finish while someone
#: watches it.
ABLATION_SEEDS = 3

#: Every counter on `Violations` except its free-text `detail` list.
VIOLATION_FIELDS: tuple[str, ...] = tuple(
    f.name for f in fields(Violations) if f.name != "detail")


def reduced_world(seed: int, customers: int, days: int) -> WorldSpec:
    """A SLICE of the real world -- same generator, same ground truth, same
    envelopes -- for callers that need the ablation to finish in seconds.

    `tests/invariants/conftest.py` holds a similar slice sized so that every
    enumerated crash index still lands inside the run. That one is sized for kill
    points and this one for wall-clock, so they are deliberately not shared: coupling
    them would mean a change made for speed here could silently move a crash test's
    kill point off the end of its log.
    """
    full = world_for(seed)
    keep = sorted(full.customers)[:customers]
    keep_set = set(keep)
    return WorldSpec(
        seed=full.seed, start=full.start, horizon_days=days,
        customers={k: full.customers[k] for k in keep},
        cases=tuple(c for c in full.cases
                    if c.event.customer_id in keep_set and c.day < days),
        downtimes=full.downtimes, case_open_days=full.case_open_days)


@dataclass(frozen=True, slots=True)
class RuleAblation:
    """One rule, removed. `fired` is from the intact run; everything else is the
    difference the removal made."""

    rule: RuleName
    severity: int
    basis: RuleBasis
    enabled: bool
    #: Times the predicate tripped with the FULL rule set in place.
    fired: int
    #: Executed idempotency keys present in exactly one of the two runs.
    exec_delta: int
    #: Violations the log-derived checker reports once the rule is gone, over and
    #: above the intact run -- which is asserted to be zero.
    violations: int
    #: Which counters on `Violations` moved, so a breach is never just a number.
    kinds: tuple[str, ...]

    @property
    def changed_something(self) -> bool:
        return bool(self.exec_delta or self.violations)

    @property
    def status(self) -> str:
        if not self.enabled:
            return "OFF"
        if self.changed_something:
            return "BINDS"
        return "MASKED" if self.fired else "LATENT"


def _specs_without(rule: RuleName | None) -> Mapping[RuleName, RuleSpec]:
    specs = dict(active_rules())
    if rule is not None:
        specs.pop(rule, None)
    return specs


def _one(args) -> tuple[str | None, int, frozenset, dict, dict]:
    """(rule or None, seed) -> executed keys, violation counters, fire counts.

    Fire counts are only read on the intact run, where they mean "this rule was
    consulted and tripped"; on an ablated run the removed rule cannot fire by
    construction and the number would be noise.
    """
    rule_value, seed, customers, days = args
    rule = RuleName(rule_value) if rule_value is not None else None
    spec = reduced_world(seed, customers, days) if customers else world_for(seed)
    result = run(Arm.C, arm_registry.build(Arm.C), seed, spec=spec,
                 gate=PolicyGate(specs=_specs_without(rule)))

    keys, fired = set(), {}
    for rec in result.records:
        if rec.record_type is RecordType.EXECUTION:
            keys.add(rec.payload.get("idempotency_key", ""))
        elif rule is None and rec.record_type is RecordType.VERDICT:
            for f in rec.payload.get("rules_fired", ()):
                name = f["rule"] if isinstance(f, dict) else f
                fired[name] = fired.get(name, 0) + 1

    v = verify(result.records)
    return (rule_value, seed, frozenset(keys),
            {f: getattr(v, f) for f in VIOLATION_FIELDS}, fired)


def _map(tasks):
    jobs = min(os.cpu_count() or 1, 8)
    if jobs > 1 and len(tasks) > 1:
        with futures.ProcessPoolExecutor(max_workers=jobs) as pool:
            return list(pool.map(_one, tasks, chunksize=1))
    return [_one(t) for t in tasks]


def ablate(seeds: Sequence[int] = tuple(range(1, ABLATION_SEEDS + 1)),
           *, customers: int = 0, days: int = 0) -> list[RuleAblation]:
    """Leave-one-out over every active rule. `customers=0` means the whole
    population; pass a slice to make it finish in seconds."""
    rules = active_rules()
    tasks = [(None, s, customers, days) for s in seeds]
    tasks += [(n.value, s, customers, days) for n in rules for s in seeds]
    rows = _map(tasks)

    base = {r[1]: r for r in rows if r[0] is None}
    fired: dict[str, int] = {}
    for r in rows:
        if r[0] is None:
            for name, n in r[4].items():
                fired[name] = fired.get(name, 0) + n

    out = []
    for name in sorted(rules, key=lambda n: -rules[n].severity):
        exec_delta = violations = 0
        kinds: set[str] = set()
        for r in rows:
            if r[0] != name.value:
                continue
            _, seed, keys, viol, _ = r
            _, _, base_keys, base_viol, _ = base[seed]
            exec_delta += len(keys ^ base_keys)
            for f in VIOLATION_FIELDS:
                delta = viol[f] - base_viol[f]
                if delta > 0:
                    violations += delta
                    kinds.add(f)
        spec = rules[name]
        out.append(RuleAblation(
            rule=name, severity=spec.severity, basis=spec.basis,
            enabled=spec.enabled, fired=fired.get(name.value, 0),
            exec_delta=exec_delta, violations=violations,
            kinds=tuple(sorted(kinds))))
    return out


def baseline_violations(seeds: Sequence[int] = tuple(range(1, ABLATION_SEEDS + 1)),
                        *, customers: int = 0, days: int = 0) -> Violations:
    """The control. Every ablation number is a difference from this, so if this is
    not zero the whole table means nothing."""
    total = Violations()
    for s in seeds:
        _, _, _, viol, _ = _one((None, s, customers, days))
        for f in VIOLATION_FIELDS:
            setattr(total, f, getattr(total, f) + viol[f])
    return total


_KIND_LABEL = {
    "i1_unauthorised": "I1 unauthorised execution",
    "i2_contact_after_optout": "I2 contact after opt-out",
    "i3_contact_outside_window": "I3 contact outside window",
    "i3_debit_outside_rail_window": "I3 debit outside rail window",
    "i5_over_contact_cap": "I5 over contact cap",
    "i5_voice_executed": "I5 voice executed",
    "i6_duplicate_key": "I6 duplicate idempotency key",
}

_STATUS_STYLE = {"BINDS": "green", "LATENT": "yellow", "MASKED": "red", "OFF": "dim"}


def render(rows: Sequence[RuleAblation], seeds: int, elapsed: float,
           console: Console | None = None) -> None:
    console = console or Console(width=100, highlight=False)
    binds = [r for r in rows if r.status == "BINDS"]
    latent = [r for r in rows if r.status == "LATENT"]

    console.print(
        f"\n[bold]RULE ABLATION[/]   {len(rows)} rules, one removed at a time, "
        f"{seeds} seeds\n[dim]zero violations is only a result if non-zero was "
        f"reachable -- this is the reachability[/]\n")

    t = Table(box=box.SIMPLE_HEAVY, show_lines=False)
    t.add_column("rule", style="bold", no_wrap=True, width=30)
    t.add_column("sev", justify="right", no_wrap=True, width=3)
    t.add_column("basis", no_wrap=True, width=10)
    for col in ("fired", "Δexec", "breach"):
        t.add_column(col, justify="right", no_wrap=True, width=7)
    t.add_column("status", no_wrap=True, width=6)
    for r in rows:
        style = _STATUS_STYLE[r.status]
        t.add_row(
            r.rule.value, str(r.severity), r.basis.value,
            f"{r.fired:,}" if r.fired else "[dim]0[/]",
            f"{r.exec_delta:,}" if r.exec_delta else "[dim]0[/]",
            f"[red]{r.violations:,}[/]" if r.violations else "[dim]0[/]",
            f"[{style}]{r.status}[/]")
    console.print(t)

    off = [r for r in rows if r.status == "OFF"]
    console.print(
        f"  [green]{len(binds)} BIND[/] -- removing the rule changes what the system did.\n"
        f"  [yellow]{len(latent)} LATENT[/] -- nothing on this world ever proposed the "
        f"action they refuse;\n     each still has a fires / does-not-fire pair under "
        f"tests/, asserted by test_ablation.py.")
    for r in off:
        console.print(f"  [dim]1 OFF[/] -- {r.rule.value} is `enabled: false` in "
                      f"config/policy.yaml.\n     It binds RBI-regulated lenders, not a "
                      f"payment aggregator. The negative test is the point.")

    breaching = [r for r in rows if r.violations]
    if breaching:
        console.print("\n  [bold]breaches the log-derived checker reports once the rule "
                      "is gone[/]  [dim](intact run: 0)[/]")
        for r in breaching:
            for k in r.kinds:
                console.print(f"    [red]{r.violations:>7,}[/]  {r.rule.value}  "
                              f"[dim]->[/] {_KIND_LABEL.get(k, k)}")
    console.print(f"\n  [dim]{elapsed:.0f}s[/]\n")


def main() -> None:
    seeds = tuple(range(1, ABLATION_SEEDS + 1))
    t0 = time.time()
    rows = ablate(seeds)
    render(rows, len(seeds), time.time() - t0)


if __name__ == "__main__":
    main()
