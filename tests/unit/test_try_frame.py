"""`recovery try` -- the case pack, and the frame it prints.

The seven files in `tests/fixtures/cases/` are the demo surface: they are what a
stranger runs to see whether this thing does anything. A demo surface nobody tests is
the part that breaks in front of a panel, so each case pins the verdict it exists to
show, and the pack as a whole has to keep covering ALLOW, MODIFY and DENY.

The width check renders at 200 columns and asserts 80. Rendering at 80 and asserting
80 cannot fail: rich has already wrapped everything to the console width, so the
check would pass on a frame that soft-wraps every line.
"""

from __future__ import annotations

import pathlib

import pytest
from rich.console import Console

from src.ui.explain import WIDTH
from src.ui.try_event import try_event

CASES = pathlib.Path(__file__).resolve().parents[1] / "fixtures" / "cases"

#: case stem -> (decision, the rule that produced it, a string the frame must carry)
EXPECTED = {
    "01_insufficient_funds_upi": ("ALLOW", "", "SEND_PRE_DEBIT_NOTICE"),
    "02_notice_matured_debit": ("MODIFY", "UPI_AUTOPAY_EXECUTION_WINDOW", "13:00 IST"),
    "03_opt_out_absorbing": ("DENY", "CONSENT_REVOKED_90D", "opt-out is absorbing"),
    "04_issuer_down": ("DENY", "ISSUER_DOWN", "the bank is down, not the customer"),
    "05_ambiguous_handoff": ("MODIFY", "LADDER_MONOTONE", "HUMAN_HANDOFF"),
    "06_inferred_consent_lapsed": ("DENY", "TCCCPR_BLOCKED_PREFERENCE",
                                   "contract discharged"),
    "07_out_of_enum_source": ("MODIFY", "LADDER_MONOTONE", "out-of-enum"),
}


def _payloads() -> list[pathlib.Path]:
    return sorted(p for p in CASES.glob("*.json") if not p.name.endswith(".context.json"))


def _run(stem: str, width: int = 200) -> str:
    payload = CASES / f"{stem}.json"
    context = CASES / f"{stem}.context.json"
    console = Console(width=width, highlight=False, record=True, force_terminal=False,
                      soft_wrap=False)
    rc = try_event(payload, context=context if context.exists() else None,
                   console=console)
    assert rc == 0, f"{stem} exited {rc}"
    return console.export_text()


def test_the_case_pack_is_exactly_the_cases_this_file_pins():
    """A case added to the directory and to nobody's expectations is an untested demo
    surface, which is the thing this file exists to prevent."""
    assert {p.stem for p in _payloads()} == set(EXPECTED)


@pytest.mark.parametrize("stem", sorted(EXPECTED))
def test_each_case_reaches_the_verdict_it_exists_to_show(stem):
    decision, rule, must_contain = EXPECTED[stem]
    text = _run(stem)
    # Collapsed, because a rule detail longer than its 30 columns is WRAPPED onto
    # continuation lines by design. Asserting on the unwrapped string would pin the
    # line breaks, and then every reworded detail would be a test failure.
    flat = " ".join(text.split())
    assert f"VERDICT {decision}" in flat, text
    if rule:
        assert rule in flat, text
    assert " ".join(must_contain.split()) in flat, text


@pytest.mark.parametrize("stem", sorted(EXPECTED))
def test_every_frame_fits_eighty_columns(stem):
    over = [(i, len(l)) for i, l in enumerate(_run(stem).split("\n"))
            if len(l.rstrip()) > WIDTH]
    assert over == [], f"{stem}: lines over {WIDTH} columns: {over}"


@pytest.mark.parametrize("stem", sorted(EXPECTED))
def test_every_frame_discloses_what_it_assumed(stem):
    """A webhook carries no consent, no preference and none of our history. Deciding
    on defaults is fine; deciding on defaults silently is not, because a reader would
    take the verdict for a property of their payload alone."""
    text = _run(stem)
    assert "a webhook carries none of this" in text
    assert "consent=" in text and "preference=" in text
    assert "dry-run port: nothing left this machine" in text


def test_the_pack_covers_all_three_decisions():
    assert {d for d, _, _ in EXPECTED.values()} == {"ALLOW", "MODIFY", "DENY"}


def test_now_defaults_to_the_webhooks_own_created_at_so_a_case_is_reproducible():
    """No wall clock enters this command. If it did, case 02 would drift in and out of
    the UPI AutoPay blocked window depending on the hour the suite ran, and the frame
    a reviewer sees would not be the frame the test pins."""
    text = _run("01_insufficient_funds_upi")
    assert "2026-08-31 12:10 IST" in text
    assert "(the webhook created_at)" in text


def test_a_context_file_changes_the_verdict_and_not_the_payload():
    """Case 06 is the trap: FULLY_BLOCKED alone does NOT deny -- TRAI's memorandum
    para 39 keeps service-under-inferred-consent lawful for the duration of the
    contract. It is the DISCHARGE that lapses consent under DPDP s.7(a). Same bytes,
    opposite verdict, and the difference is entirely in the context."""
    denied = _run("06_inferred_consent_lapsed")
    assert "VERDICT  DENY" in denied

    console = Console(width=200, highlight=False, record=True, force_terminal=False)
    try_event(CASES / "06_inferred_consent_lapsed.json", console=console)
    assert "VERDICT  ALLOW" in console.export_text()
