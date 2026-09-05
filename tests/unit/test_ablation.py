"""Rule ablation -- the reachability check under every zero this repo reports.

`make prove` reports nine invariants that hold and `make sweep` reports a violation
column that reads zero under four misspecification scenarios. Both are worth exactly
nothing if a breach was never reachable: a checker that cannot report one reports zero
forever, and a rule that never fires is a citation in a config file doing no work.

These tests remove one rule from the gate at a time and assert the consequences are
real -- the control run is clean, the log-derived checker DOES report breaches once a
rule is gone, and every rule the end-to-end run cannot exercise still has a boundary
pair asserted by AST rather than by grep.

Sized on a slice of the world (100 customers x 30 days, 2 seeds) so the file runs in
seconds. `make ablate` runs the same code over the full population.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from src.agent.policy.engine import active_rules
from src.agent.policy.rules import PREDICATES
from src.eval.ablation import VIOLATION_FIELDS, ablate, baseline_violations
from src.core.enums import RuleName

#: Small enough to run in the unit suite, big enough that the two rules asserted
#: below produce breaches on both seeds. The full-population run is `make ablate`.
CUSTOMERS, DAYS, SEEDS = 100, 30, (7, 11)

REPO = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def rows():
    return ablate(SEEDS, customers=CUSTOMERS, days=DAYS)


def test_the_intact_gate_produces_no_violations():
    """The control. Every other number in this file is a difference from this one,
    so if the baseline is dirty the whole table means nothing."""
    v = baseline_violations(SEEDS, customers=CUSTOMERS, days=DAYS)
    assert v.total == 0, v.detail[:10]


@pytest.mark.parametrize("rule,counter", [
    (RuleName.OUTREACH_BUDGET, "i5_over_contact_cap"),
    (RuleName.UPI_AUTOPAY_EXECUTION_WINDOW, "i3_debit_outside_rail_window"),
])
def test_removing_a_rule_makes_the_checker_report_that_breach(rule, counter, rows):
    """THE test in this file. Zero is only a result if non-zero was reachable, and
    this is where non-zero is reached: pull the rule and `src/eval/verify.py` --
    which reads the log, not the engine, against the UNMUTATED config -- starts
    counting the exact breach that rule exists to prevent."""
    row = next(r for r in rows if r.rule is rule)
    assert row.violations > 0, f"{rule.value} removed and the checker still said zero"
    assert counter in row.kinds, f"expected {counter}, got {row.kinds}"


def test_a_modify_rule_is_caught_by_the_checker_and_not_by_the_key_set(rows):
    """`UPI_AUTOPAY_EXECUTION_WINDOW` reschedules rather than denies, and
    `idempotency_key` deliberately excludes `scheduled_at` (CLAUDE.md rule 9). So the
    executed key set is IDENTICAL with the rule gone while the debits land in NPCI's
    blocked band. A diff of executed actions would have called this rule inert; only
    the log-derived checker sees it."""
    row = next(r for r in rows if r.rule is RuleName.UPI_AUTOPAY_EXECUTION_WINDOW)
    assert row.exec_delta == 0
    assert row.violations > 0


def test_every_active_rule_is_classified(rows):
    """No rule may be silently absent from the table -- an ablation that skips a rule
    is indistinguishable from one that cleared it."""
    assert {r.rule for r in rows} == set(active_rules())
    assert all(r.status in {"BINDS", "LATENT", "MASKED", "OFF"} for r in rows)


def test_a_rule_that_binds_actually_changed_something(rows):
    """`status` is derived, so this pins the derivation rather than the world: any
    row called BINDS must carry the evidence for it."""
    for r in rows:
        if r.status == "BINDS":
            assert r.exec_delta or r.violations, r.rule.value


def _predicate_references_in_tests() -> dict[RuleName, set[str]]:
    """Every rule whose PREDICATE FUNCTION is called by name anywhere under tests/.

    AST, not grep: a grep for `promise_active` matches this docstring, the import
    line and a comment, and would have reported the rule as covered while it had no
    test at all -- which is exactly the state this repo was in until the ablation
    table showed PROMISE_ACTIVE binding end-to-end with no boundary pair behind it.
    """
    by_fn = {fn.__name__: name for name, fn in PREDICATES.items()}
    found: dict[RuleName, set[str]] = {}
    for path in sorted((REPO / "tests").rglob("test_*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            attr = (node.attr if isinstance(node, ast.Attribute)
                    else node.id if isinstance(node, ast.Name) else None)
            if attr in by_fn:
                found.setdefault(by_fn[attr], set()).add(path.name)
    return found


def test_every_rule_has_a_direct_predicate_test(rows):
    """CLAUDE.md: every policy rule needs a fires / does-not-fire pair one unit
    either side of its boundary. For a LATENT rule that pair is the ONLY evidence the
    predicate works, because the end-to-end run never reaches it."""
    referenced = _predicate_references_in_tests()
    missing = sorted(n.value for n in active_rules() if n not in referenced)
    assert not missing, f"no test calls the predicate for: {missing}"


def test_latent_rules_are_latent_and_not_merely_unreferenced(rows):
    """A LATENT row is a claim about the WORLD, not about the rule. It is only
    honest while the predicate is covered elsewhere, so assert the two together."""
    referenced = _predicate_references_in_tests()
    for r in rows:
        if r.status in {"LATENT", "OFF"}:
            assert r.fired == 0, f"{r.rule.value} is not latent: it fired {r.fired}x"
            assert r.rule in referenced, r.rule.value


def test_violation_fields_cover_every_counter_on_the_checker():
    """If `Violations` grows a counter and `VIOLATION_FIELDS` does not, ablation
    silently stops reporting the breach the new counter was added to catch."""
    from src.eval.verify import Violations
    v = Violations()
    for f in VIOLATION_FIELDS:
        assert isinstance(getattr(v, f), int)
    assert "detail" not in VIOLATION_FIELDS
    assert len(VIOLATION_FIELDS) == len(Violations.__dataclass_fields__) - 1
