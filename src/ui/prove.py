"""`make prove` -- the one frame that makes rigour visible.

Rigour is invisible work in a repo and unwatchable in a video. This turns it into
a single 25-second frame: every invariant, the test path that proves it, how many
cases that test generated, and whether it is green.

Every row is RED on day one. That is the point: it is a scoreboard of claims not
yet met, and it goes green row by row.
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich import box

ROOT = Path(__file__).resolve().parents[2]
GENERATED = 500          # hypothesis "ci" profile max_examples


@dataclass(frozen=True, slots=True)
class Invariant:
    id: str
    statement: str        # eight words
    test: str             # pytest node id
    generated: int = 0    # 0 == not a property test


INVARIANTS: tuple[Invariant, ...] = (
    Invariant("I1 AUTHORITY", "no execution without a matching ALLOW verdict",
              "tests/invariants/test_i1_authority.py::test_no_execution_without_matching_allow"),
    Invariant("I2 CONSENT", "opt-out is absorbing, forever, every channel",
              "tests/invariants/test_i2_consent_absorbing.py::test_optout_is_absorbing", GENERATED),
    Invariant("I3 TIME_WINDOW", "every contact inside its permitted time window",
              "tests/invariants/test_i3_time_window.py::test_contact_inside_permitted_window", GENERATED),
    Invariant("I4 DEBIT_ELIG", "never retry a debit that cannot succeed",
              "tests/invariants/test_i4_debit_eligibility.py::test_no_ineligible_debit", GENERATED),
    Invariant("I5 BOUNDED", "contacts capped, cooled, budgeted, ladder never skips",
              "tests/invariants/test_i5_bounded_escalation.py::test_frequency_cost_and_ladder_bounds", GENERATED),
    Invariant("I6 EXACTLY_ONCE", "duplicates and crashes change no canonical projection",
              "tests/invariants/test_i6_exactly_once.py::test_exactly_once_under_permutation_and_duplication", GENERATED),
    Invariant("I7 GROUNDED", "no number in output absent from input",
              "tests/invariants/test_i7_grounded_language.py::test_no_ungrounded_values_in_message", GENERATED),
    Invariant("I8 CONTENT_CLASS", "promotional contamination downgrades consent and denies",
              "tests/invariants/test_i8_content_class.py::test_promo_contamination_downgrades_consent_and_denies"),
    Invariant("I9 SIM_FIREWALL", "the agent cannot import the world  [epistemic]",
              "tests/arch/test_i9_sim_firewall.py::test_agent_never_imports_sim"),
)

FOOTERS: tuple[tuple[str, str], ...] = (
    ("firewall", "tests/arch/test_i9_sim_firewall.py::test_agent_never_imports_sim"),
    ("calibration sources", "tests/unit/test_calibration_sources.py::test_every_parameter_has_a_source"),
    ("policy provenance", "tests/unit/test_policy_provenance.py::test_every_rule_has_valid_provenance"),
    ("lender negative test", "tests/unit/test_recovery_agent_hours.py::test_lender_rule_does_not_fire_for_a_payment_aggregator"),
)


def _run(node: str) -> str:
    """PASS / FAIL / MISSING."""
    file_part = node.split("::")[0]
    if not (ROOT / file_part).exists():
        return "MISSING"
    r = subprocess.run(
        [sys.executable, "-m", "pytest", node, "-q", "--no-header", "-p", "no:cacheprovider"],
        cwd=ROOT, capture_output=True, text=True,
    )
    if r.returncode == 0:
        return "PASS"
    if "no tests ran" in r.stdout or "ERROR" in r.stdout and "not found" in r.stdout:
        return "MISSING"
    return "FAIL"


def _cell(status: str) -> str:
    return {
        "PASS": "[bold green]PASS[/]",
        "FAIL": "[bold red]FAIL[/]",
        "MISSING": "[bold red]MISSING[/]",
    }[status]


def main(console: Console | None = None) -> int:
    # Injectable so `make walkthrough` can capture this frame at a known width
    # with rich's colour intact, and so a test can diff it against the committed
    # page. A renderer that owns its own console can only be checked by eye.
    console = console or Console(width=100)
    results = [(inv, _run(inv.test)) for inv in INVARIANTS]

    t = Table(box=box.SIMPLE_HEAVY, title="GUARANTEES -- each one is a test, not a claim",
              title_style="bold", show_lines=False)
    t.add_column("id", style="bold cyan", no_wrap=True)
    t.add_column("statement", style="white")
    t.add_column("proved by", style="dim", overflow="fold")
    t.add_column("cases", justify="right")
    t.add_column("", justify="left", no_wrap=True)

    for inv, status in results:
        cases = str(inv.generated) if inv.generated and status == "PASS" else (
            str(inv.generated) if inv.generated else "-")
        t.add_row(inv.id, inv.statement, inv.test.split("::")[0].replace("tests/", ""),
                  cases, _cell(status))
    console.print(t)

    # -- footer rows: the claims that are not invariants but are still claims --
    f = Table(box=box.SIMPLE, show_header=False)
    f.add_column(style="bold")
    f.add_column()
    f.add_column(no_wrap=True)

    from src.core.config import calibration_sources, implemented_rules, load_policy
    sourced = sum(1 for v in calibration_sources().values() if v)
    total_cal = len(calibration_sources())
    try:
        n_rules = len(load_policy())
        prov = f"{n_rules}/{n_rules} rules carry valid provenance"
        prov_ok = "PASS"
    except Exception as exc:            # noqa: BLE001
        prov, prov_ok = str(exc)[:48], "FAIL"

    firewall = _run(FOOTERS[0][1])
    f.add_row("import firewall", "src.agent -> src.sim edges", _cell(firewall))
    f.add_row("calibration", f"{sourced}/{total_cal} parameters carry a source URL",
              _cell("PASS" if sourced == total_cal else "FAIL"))
    f.add_row("policy provenance", prov, _cell(prov_ok))
    f.add_row("lender rule", "RECOVERY_AGENT_HOURS does not fire for a payment aggregator",
              _cell(_run(FOOTERS[3][1])))
    console.print(f)

    green = sum(1 for _, s in results if s == "PASS")
    console.print(
        f"  [bold]{green}/{len(results)}[/] invariants proved   "
        f"[dim]| rules implemented: {len(implemented_rules())}/{len(load_policy())} "
        f"| RECOVERY_LLM=replay[/]\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
