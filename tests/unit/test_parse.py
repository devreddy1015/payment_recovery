"""Relative-date resolution, at the boundaries.

A resolved date is a commitment the system acts on: it suppresses every contact until
it passes. So it is resolved by code, against the MESSAGE date, and tested one unit
either side -- not delegated to free-text generation and hoped about.

These tests do NOT measure parser accuracy. Accuracy needs the hand-labelled corpus
in `tests/fixtures/replies.jsonl`, which is not in this repo; `src/eval/replies.py`
refuses to report a number without it rather than inventing one.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src.agent.lang.parse import (
    LexicalIntent,
    parse,
    resolve_amount,
    resolve_date,
)
from src.core.config import cal
from src.core.enums import Intent
from src.core.types import IST, Money

# A Saturday, mid-month, so "next month" and "next occurrence of the 3rd" differ.
MSG = datetime(2026, 9, 12, 11, 4, tzinfo=IST)


def _d(text: str):
    return resolve_date(text, MSG)


@pytest.mark.parametrize("text,days", [
    ("aaj hi kar dunga", 0), ("abhi karta hoon", 0),
    ("kal kar dunga", 1), ("parso pay kar dunga", 2),
    ("5 din mein kar dunga", 5), ("do din mein", 2),
    ("agle hafte kar dunga", 7), ("is hafte", 3), ("agle mahine", 30),
])
def test_relative_phrases_resolve_to_the_right_offset(text, days):
    assert _d(text).when == MSG + timedelta(days=days), _d(text).basis


def test_a_day_of_month_resolves_to_the_NEXT_occurrence():
    """The 12th is the message date. "3 tarikh" is next month's 3rd; "20 tarikh" is
    this month's 20th. Resolving to the past would put every promise in the past and
    PROMISE_ACTIVE would suppress nothing, silently."""
    assert _d("3 tarikh ko kar dunga").when.date().isoformat() == "2026-10-03"
    assert _d("20 tarikh tak").when.date().isoformat() == "2026-09-20"
    assert _d("12 tarikh").when.date().isoformat() == "2026-09-12", "today counts"


def test_hinglish_ordinals_resolve_like_numerals():
    assert _d("pehli tarikh ko").when.date().isoformat() == "2026-10-01"
    assert _d("panch tarikh").when.date().isoformat() == "2026-10-05"


def test_a_day_of_month_that_does_not_exist_rolls_forward():
    """"31 tarikh" in a 30-day month must not raise, and must not silently become the
    30th of a month the customer did not name."""
    feb = datetime(2026, 2, 10, 11, 0, tzinfo=IST)
    got = resolve_date("31 tarikh ko", feb).when
    assert got is not None and got.day == 31


def test_salary_resolves_to_the_next_payday_from_config():
    """Not a hardcoded 1st. It reads `payday.day_of_month`, so the scheduler and the
    parser cannot drift apart."""
    dom = int(cal("payday.day_of_month"))
    got = _d("salary aane ke baad kar dunga").when
    assert got is not None and got.day == dom
    assert got > MSG


def test_resolution_is_anchored_to_the_message_date_never_to_now():
    """Anchoring to `now` would make a promise drift every time the log is re-read,
    and `recovery replay` would print a different date than the run acted on."""
    early = resolve_date("kal kar dunga", MSG).when
    later = resolve_date("kal kar dunga", MSG + timedelta(days=100)).when
    assert (later - early).days == 100


def test_no_date_phrase_returns_none_with_a_stated_basis():
    r = _d("kar dunga bhai")
    assert r.when is None and "no date phrase" in r.basis


def test_the_resolver_records_which_rule_fired():
    """A wrong date has to be traceable to the phrase that produced it, not to "the
    model said so"."""
    assert _d("kal kar dunga").basis == "'kal'"
    assert _d("3 tarikh ko").basis == "numeric tarikh"
    assert _d("salary ke baad").basis == "salary -> next payday"


# --- intent ------------------------------------------------------------------ #

@pytest.mark.parametrize("text,intent", [
    ("kal kar dunga pakka", Intent.PROMISE),
    ("subscription cancel kar do", Intent.REFUSAL),
    ("maine to kar diya tha, paisa kat gaya", Intent.DISPUTE),
    ("STOP. mujhe message mat bhejo", Intent.OPT_OUT),
    ("theek hai", Intent.UNCLEAR),
])
def test_lexical_intent_baseline(text, intent):
    assert LexicalIntent().classify(text)[0] is intent


def test_opt_out_wins_over_a_promise_in_the_same_message():
    """Precedence is safety-first and explicitly ordered. A reply that both promises
    and opts out is an OPT-OUT: reading it the other way costs a consent breach, and
    those are not symmetric with a lost recovery."""
    text = "kal kar dunga par mujhe message mat bhejo"
    assert LexicalIntent().classify(text)[0] is Intent.OPT_OUT


# --- amounts ----------------------------------------------------------------- #

def test_amounts_resolve_to_integer_paise():
    assert resolve_amount("500 rupaye bhej dunga", None) == Money(50_000)
    assert resolve_amount("Rs 1,200 kar dunga", None) == Money(120_000)
    assert resolve_amount("aadha abhi kar deta hoon", Money(499_900)) == Money(249_950)
    assert resolve_amount("kar dunga", Money(499_900)) is None


# --- the whole parse --------------------------------------------------------- #

def test_a_promise_beyond_the_horizon_is_downgraded_not_honoured():
    """"agle saal" must not silently suppress a customer for a year."""
    horizon = int(cal("promise.max_horizon_days"))
    p = parse(f"{horizon + 40} din mein kar dunga", event_id="e", customer_id="c",
              message_at=MSG)
    assert p.downgraded and p.promise.intent is Intent.UNCLEAR
    assert p.promise.promised_at is None


def test_a_promise_with_no_date_commits_us_to_nothing():
    """"I'll pay soon" is a sentiment, not a commitment. It stays a PROMISE for the
    record, but with no date it must suppress nothing."""
    p = parse("kar dunga bhai", event_id="e", customer_id="c", message_at=MSG)
    assert p.promise.intent is Intent.PROMISE
    assert p.promise.promised_at is None
    assert "no suppression" in p.detail


def test_unparseable_text_falls_back_to_unclear_deterministically():
    for junk in ("", "...", "😀😀", "asdkjhasd", "\\x00\\x01"):
        p = parse(junk, event_id="e", customer_id="c", message_at=MSG)
        assert p.promise.intent is Intent.UNCLEAR
        assert p.promise.promised_at is None
