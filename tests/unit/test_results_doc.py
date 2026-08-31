"""The README's numbers must be numbers a run actually produced.

`docs/RESULTS.md` is generated from a real 30-seed run. This file does two things:

  * a FAST check that every number quoted in README.md appears verbatim in
    RESULTS.md, so a hand-typed headline is a build failure;
  * a SLOW check that regenerates RESULTS.md and diffs it, so the generated file
    cannot drift from the code that generates it.

A README number nobody can reproduce is the single most expensive thing to be caught
on in front of a panel, and it is entirely preventable by a test.
"""

from __future__ import annotations

import difflib
import pathlib
import re

import pytest

from src.eval.headline import DEFAULT_SEEDS, TARGET, render

ROOT = pathlib.Path(__file__).resolve().parents[2]
README = ROOT / "README.md"
#: Both GENERATED artifacts. A README number must appear in one of them, because a
#: number that appears in neither is a number no run produced.
REPORT = ROOT / "docs" / "report.html"


def _generated() -> str:
    out = TARGET.read_text(encoding="utf-8")
    if REPORT.exists():
        out += REPORT.read_text(encoding="utf-8")
    return out

#: Numbers in the README that are prose, not results: rule severities, clause
#: numbers, dates, config values and counts that other tests already pin.
ALLOWED_PROSE = {
    "0.18", "0.811", "0.82", "16", "9", "8", "30", "400", "45", "24", "10", "4",
    "1,210", "15,000", "1,00,000", "50,000", "20", "21", "0", "1", "2", "3", "5", "6",
    "36", "500", "2026", "2025", "2018", "215", "396", "6", "500",
}


def _percentages(text: str) -> set[str]:
    return set(re.findall(r"[+−-]\d+\.\d%", text))


def test_every_headline_percentage_in_the_readme_is_in_the_generated_results():
    readme = README.read_text(encoding="utf-8")
    results = _generated()
    # The README uses a Unicode minus in the table; the generator emits ASCII.
    def normalise(x: str) -> str:
        return x.replace("−", "-").replace("&minus;", "-")
    missing = sorted(p for p in _percentages(readme)
                     if normalise(p) not in normalise(results))
    assert missing == [], (
        f"percentages in README.md that no run produced: {missing}. "
        "Regenerate with `make results` and copy from docs/RESULTS.md.")


def test_the_confidence_intervals_in_the_readme_are_in_the_generated_results():
    readme = README.read_text(encoding="utf-8").replace("−", "-")
    results = _generated()
    intervals = re.findall(r"\[[+-][\d,]+, [+-][\d,]+\]", readme)
    assert intervals, "the README must quote at least one interval"
    missing = [i for i in intervals if i not in results]
    assert missing == [], f"intervals in README.md that no run produced: {missing}"


def test_the_readme_reports_the_rail_it_loses_on():
    """The card rail is the uncomfortable result. If it ever quietly disappears from
    the README, this repo has stopped being the thing it claims to be.

    Read against the GENERATED file, not against a literal. An earlier version of
    this test hardcoded the percentage and went red when the number legitimately
    moved -- which trains you to edit the test, which is exactly how a test like this
    stops protecting anything."""
    readme = README.read_text(encoding="utf-8").replace("−", "-")
    results = TARGET.read_text(encoding="utf-8")
    row = next(l for l in results.splitlines() if "`card_subscription`" in l)
    pct = re.search(r"\*\*(-\d+\.\d)%\*\*", row)
    assert pct, f"the card row no longer reports a NEGATIVE lift: {row}"
    assert f"{pct.group(1)}%" in readme, (
        f"README does not report the card rail's {pct.group(1)}% loss")
    assert "card_subscription" in readme
    assert "24-hour cl.6(a) pre-transaction notice" in readme


def test_the_readme_says_what_the_numbers_do_not_prove():
    readme = README.read_text(encoding="utf-8")
    for phrase in ("This runs on a simulator I wrote",
                   "I cannot claim real-world lift",
                   "breaches of **my encoded policy rules**",
                   "as reported"):
        assert phrase in readme, f"missing from the honesty section: {phrase!r}"


def test_the_readme_never_calls_arm_d_a_lawbreaker():
    readme = README.read_text(encoding="utf-8").lower()
    for forbidden in ("violations of law", "breaks the law", "illegal debit"):
        assert forbidden not in readme


def test_nothing_anywhere_cites_a_test_file_that_does_not_exist():
    """Wider than the README check below, and it exists because the narrow one missed.

    `config/pricing.yaml` opened with *"Cost accounting is ASSERTED, not estimated.
    tests/unit/test_cost_accounting.py checks the arithmetic against recorded
    response.usage"*. That file never existed. The comment was the only reference to
    it in the repo, and it sat there reassuring me for most of the build while `src/llm/`
    had no test at all.

    A citation is a claim. This sweeps every doc and every config for one.
    """
    sources = [ROOT / "README.md", ROOT / "CLAUDE.md",
               *(ROOT / "docs").glob("*.md"), *(ROOT / "config").glob("*.yaml")]
    missing = []
    for src in sources:
        if not src.exists():
            continue
        for cited in re.findall(r"tests/[A-Za-z0-9_/]+\.py", src.read_text(encoding="utf-8")):
            if not (ROOT / cited).exists():
                missing.append(f"{src.relative_to(ROOT)} -> {cited}")
    assert missing == [], f"cited but absent: {missing}"


def test_every_invariant_links_to_a_file_that_exists():
    readme = README.read_text(encoding="utf-8")
    for link in re.findall(r"\]\((tests/[^)]+\.py)\)", readme):
        assert (ROOT / link).exists(), f"README links a test that does not exist: {link}"
    for link in re.findall(r"\]\((docs/[^)]+\.md|config/[^)]+\.yaml|[A-Z]+\.md)\)", readme):
        assert (ROOT / link).exists(), f"README links a file that does not exist: {link}"


@pytest.mark.slow
def test_the_generated_results_match_a_fresh_run():
    want, got = render(DEFAULT_SEEDS), TARGET.read_text(encoding="utf-8")
    if want != got:
        diff = "\n".join(list(difflib.unified_diff(
            got.splitlines(), want.splitlines(),
            "docs/RESULTS.md", "fresh run", lineterm=""))[:40])
        raise AssertionError("docs/RESULTS.md is stale; run `make results`\n" + diff)


def test_the_committed_report_exists_and_is_self_contained():
    """`make report` writes out/report.html and a committed copy. Self-contained
    means no server, no framework, no external asset: every chart is a base64 PNG in
    the file. A reviewer opens it from a clone with no build step."""
    assert REPORT.exists(), "run `make report`"
    html = REPORT.read_text(encoding="utf-8")
    assert html.count("data:image/png;base64,") >= 4
    assert "<script" not in html.lower(), "a build artifact needs no javascript"
    assert "http://" not in html and "https://" not in html.replace("https://razorpay", "")
    assert "git " in html, "the report must carry the SHA it was built from"


def test_the_report_states_what_the_breach_count_is_not():
    """The one sentence that stops the Arm D chart being read as a legal finding."""
    html = REPORT.read_text(encoding="utf-8")
    assert "It is not a legal finding" in html
    assert "MY predicates on a synthetic population" in html


def test_the_misspecification_column_reads_zero_in_the_report():
    """"The safety result does not depend on my failure model being right" is the
    load-bearing claim of that table. If a scenario ever shows a non-zero violation
    count, the README sentence is false and this test says so."""
    html = REPORT.read_text(encoding="utf-8")
    tail = html.split("What survives the world being wrong", 1)[1]
    table = tail.split("</table>", 1)[0]
    cells = re.findall(r"<td class='(good|bad)'>(\d+)</td>", table)
    assert cells, "no violation column found in the misspecification table"
    assert all(cls == "good" and n == "0" for cls, n in cells), cells
