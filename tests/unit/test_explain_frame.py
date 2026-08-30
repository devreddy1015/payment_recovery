"""The `recovery explain` frame must be the one docs/DEMO.md specifies.

"the CLI prints the frame DEMO.md specifies" is a done-condition on every session,
not a nicety. If the frame and the doc drift, the video is rehearsing something the
repo no longer does.
"""

from __future__ import annotations

import pathlib
import re

from rich.console import Console

from src.agent.policy.engine import active_rules, decide_to_fixed_point
from src.core.enums import Decision, RuleName
from src.ui.explain import WIDTH, load_case, render

ROOT = pathlib.Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "aggressive_retry.json"


def _frame() -> list[str]:
    proposal, event, customer, history, now = load_case(FIXTURE)
    verdict = decide_to_fixed_point(proposal, event, customer, history, now,
                                    specs=active_rules())
    console = Console(width=WIDTH, highlight=False, record=True, force_terminal=False)
    render(verdict, proposal, event, console)
    return console.export_text().rstrip("\n").split("\n")


def test_the_frame_fits_eighty_columns():
    over = [(i, len(l)) for i, l in enumerate(_frame()) if len(l.rstrip()) > WIDTH]
    assert over == [], f"lines over {WIDTH} columns: {over}"


def test_the_ladder_is_exactly_the_two_rules_the_cold_open_shows():
    text = "\n".join(_frame())
    assert "15 rules evaluated, 2 fired" in text
    assert re.search(r"UPI_AUTOPAY_EXECUTION_WINDOW\s+MODIFY\s+sev 25\s+"
                     r"20:40 in blocked 17:00-21:30", text)
    assert re.search(r"PREDEBIT_NOTICE_NOT_MATURE\s+DENY\s+sev 88\s+"
                     r"notice 4h old, 24h required", text)


def test_the_strictest_rule_sits_immediately_above_the_verdict():
    """A reading decision, and a load-bearing one: the DENY the reader is told about
    must be the line their eye is already on."""
    lines = [l for l in _frame() if l.strip()]
    verdict_idx = next(i for i, l in enumerate(lines) if l.startswith("  VERDICT"))
    assert "binds=issuer" in lines[verdict_idx - 1]
    assert "RBI/DPSS/2026-27/396" in lines[verdict_idx - 2]
    assert "PREDEBIT_NOTICE_NOT_MATURE" in lines[verdict_idx - 3]


def test_the_frame_prints_the_clause_the_effective_date_and_who_it_binds():
    text = "\n".join(_frame())
    assert "RBI/DPSS/2026-27/396 cl.6(a), 21 Apr 2026" in text
    assert "binds=issuer -> reaches us via cl.10(c)" in text, (
        "cl.6(a) binds the ISSUER; it reaches a merchant only via cl.10(c), and the "
        "frame has to say so or the claim on screen is wrong")


def test_the_npci_window_is_marked_as_reported_on_screen():
    """npci.org.in returns 403 to automated fetch and we have not read the PDF. The
    caveat belongs on the frame, not only in the docs."""
    assert "(as reported)" in "\n".join(_frame())


def test_the_verdict_is_deny_and_nothing_was_executed():
    text = "\n".join(_frame())
    assert "VERDICT  DENY   rule=PREDEBIT_NOTICE_NOT_MATURE   (strictest of 2)" in text
    assert "EXECUTOR refused.    0 debits.    0 messages." in text


def test_the_demo_doc_and_the_frame_agree_on_the_ladder():
    demo = (ROOT / "docs" / "DEMO.md").read_text(encoding="utf-8")
    for line in ("UPI_AUTOPAY_EXECUTION_WINDOW  MODIFY  sev 25  20:40 in blocked 17:00-21:30",
                 "PREDEBIT_NOTICE_NOT_MATURE    DENY    sev 88  notice 4h old, 24h required",
                 "VERDICT  DENY   rule=PREDEBIT_NOTICE_NOT_MATURE   (strictest of 2)"):
        assert line in demo, f"docs/DEMO.md no longer specifies: {line}"
        assert line in "\n".join(_frame()), f"the CLI no longer prints: {line}"
