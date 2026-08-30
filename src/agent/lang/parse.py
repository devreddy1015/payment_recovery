"""M8B -- romanised Hinglish reply to a structured `PromiseToPay`.

Two layers, and the split matters.

**Relative-date resolution is deterministic and lives here.** "kal", "agle hafte",
"salary ke baad", "1 tarikh ko", "pehli tarikh" resolve against the MESSAGE DATE by
code, never by a model. A date is a commitment the system will act on -- it
suppresses every contact until it passes -- so it is exactly the wrong thing to
delegate to free-text generation, and it is exactly the right thing to unit-test at
the boundary.

**Intent classification has a model seam** (`ModelIntent`) and a deterministic
baseline (`LexicalIntent`). The baseline is what runs today, because this machine has
no Anthropic credentials and `fixtures/llm_cache/` is empty. Reported accuracy for
either is meaningless without the hand-labelled corpus; see `src/eval/replies.py`,
which refuses to invent one.

Intent precedence is SAFETY-FIRST and explicitly ordered:
`OPT_OUT > DISPUTE > REFUSAL > PROMISE > UNCLEAR`. "band karo" can mean "stop the
messages" or "cancel the subscription"; reading it as an opt-out costs a recovery,
and reading it as a refusal costs a consent breach. Those are not symmetric.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Mapping, Protocol, Sequence, runtime_checkable

from src.core.config import cal
from src.core.enums import Intent
from src.core.types import CustomerId, EventId, Money, PromiseToPay, ensure_ist

VERSION = "parse.v1"

# --------------------------------------------------------------------------- #
# Relative-date resolution -- deterministic, and the part that is actually hard
# --------------------------------------------------------------------------- #

#: Hindi/Hinglish ordinals for "N tarikh". `pehli` = 1st, `do`/`dusri` = 2nd, ...
_ORDINALS: Mapping[str, int] = {
    "pehli": 1, "pehle": 1, "ek": 1, "do": 2, "dusri": 2, "teen": 3, "teesri": 3,
    "char": 4, "chauthi": 4, "panch": 5, "paanch": 5, "chhe": 6, "che": 6,
    "saat": 7, "aath": 8, "nau": 9, "das": 10, "pandrah": 15, "bees": 20,
    "pachees": 25, "tees": 30,
}

_DAY_OFFSETS: Mapping[str, int] = {
    "aaj": 0, "abhi": 0, "turant": 0,
    "kal": 1, "kl": 1,
    "parso": 2, "parson": 2,
}


@dataclass(frozen=True, slots=True)
class Resolution:
    when: datetime | None
    #: WHICH rule resolved it. Recorded on the promise so a wrong date can be traced
    #: to the phrase that produced it rather than to "the model said so".
    basis: str


def _next_dom(anchor: datetime, dom: int) -> datetime:
    """The next occurrence of a day-of-month at or after `anchor`."""
    y, m = anchor.year, anchor.month
    for _ in range(3):
        try:
            candidate = anchor.replace(year=y, month=m, day=dom)
        except ValueError:                     # e.g. 31st of a 30-day month
            m, y = (m % 12) + 1, y + (1 if m == 12 else 0)
            continue
        if candidate.date() >= anchor.date():
            return candidate
        m, y = (m % 12) + 1, y + (1 if m == 12 else 0)
    return anchor


def resolve_date(text: str, message_at: datetime) -> Resolution:
    """Resolve a relative date against the MESSAGE date. Never against `now`.

    Anchoring to `now` would make a promise drift every time the log is re-read, and
    `recovery replay` would print a different date than the run acted on.
    """
    t = text.lower()
    message_at = ensure_ist(message_at)

    # "3 tarikh ko", "1 tarikh tak", "pehli tarikh"
    m = re.search(r"(\d{1,2})\s*(?:tarikh|tareekh|tarik)", t)
    if m:
        return Resolution(_next_dom(message_at, int(m.group(1))), "numeric tarikh")
    m = re.search(r"(\w+)\s*(?:tarikh|tareekh|tarik)", t)
    if m and m.group(1) in _ORDINALS:
        return Resolution(_next_dom(message_at, _ORDINALS[m.group(1)]),
                          "ordinal tarikh")

    # "salary ke baad", "salary aane ke baad" -> the next payday
    if re.search(r"salary|tankhwah|paisa aane|paise aane", t):
        dom = int(cal("payday.day_of_month"))
        return Resolution(_next_dom(message_at + timedelta(days=1), dom),
                          "salary -> next payday")

    # "5 din mein", "do din baad"
    m = re.search(r"(\d{1,2})\s*din", t)
    if m:
        return Resolution(message_at + timedelta(days=int(m.group(1))), "N din")
    m = re.search(r"(\w+)\s*din", t)
    if m and m.group(1) in _ORDINALS:
        return Resolution(message_at + timedelta(days=_ORDINALS[m.group(1)]),
                          "ordinal din")

    # "agle hafte", "is hafte", "agle mahine"
    if re.search(r"agle\s*hafte|next week|agle hafta", t):
        return Resolution(message_at + timedelta(days=7), "agle hafte")
    if re.search(r"is\s*hafte|this week", t):
        return Resolution(message_at + timedelta(days=3), "is hafte")
    if re.search(r"agle\s*mah?ine|next month", t):
        return Resolution(message_at + timedelta(days=30), "agle mahine")

    for word, offset in _DAY_OFFSETS.items():
        if re.search(rf"(?<!\w){word}(?!\w)", t):
            return Resolution(message_at + timedelta(days=offset), f"'{word}'")
    return Resolution(None, "no date phrase found")


def resolve_amount(text: str, full_amount: Money | None) -> Money | None:
    """"500 rupaye", "Rs 500", "aadha" (half). Returns paise, never a float."""
    t = text.lower()
    m = re.search(r"(?:rs\.?|rupees?|rupaye|rupaiya)\s*([\d,]+)", t) \
        or re.search(r"([\d,]+)\s*(?:rs\.?|rupees?|rupaye|rupaiya)", t)
    if m:
        return Money(int(m.group(1).replace(",", "")) * 100)
    if full_amount is not None and re.search(r"(?<!\w)(aadha|adha|half)(?!\w)", t):
        return Money(int(full_amount) // 2)
    return None


# --------------------------------------------------------------------------- #
# Intent
# --------------------------------------------------------------------------- #

#: Checked in THIS order. Safety-first, and the order is the design.
INTENT_LEXICON: Sequence[tuple[Intent, Sequence[str]]] = (
    (Intent.OPT_OUT, ("stop", "unsubscribe", "mat bhejo", "mat bhejna", "message band",
                      "msg band", "block karo", "pareshan mat", "dnd")),
    (Intent.DISPUTE, ("galat", "already paid", "paisa kat", "paise kat", "kat gaya",
                      "maine to kar diya", "maine kar diya", "double charge",
                      "refund", "wrong")),
    (Intent.REFUSAL, ("nahi karunga", "nahi karungi", "nahi doonga", "nahi dunga",
                      "cancel kar", "subscription band", "nahi chahiye",
                      "band kar do", "nahi hoga")),
    (Intent.PROMISE, ("kar dunga", "kar dungi", "kar dena", "kar deta hu",
                      "pay karunga", "pay karungi", "bhej dunga", "bhej dungi",
                      "ho jayega", "kar deta hoon", "de dunga", "tak kar", "pakka",
                      "try karo", "dobara try")),
)


@runtime_checkable
class IntentClassifier(Protocol):
    name: str

    def classify(self, text: str) -> tuple[Intent, float]: ...


class LexicalIntent:
    """Deterministic baseline. Zero tokens.

    It is a baseline and it is labelled as one. Its accuracy is unknown, because
    measuring it needs the hand-labelled corpus that is not in this repo.
    """

    name = "lexical.v1"

    def classify(self, text: str) -> tuple[Intent, float]:
        t = text.lower()
        hits = []
        for intent, tokens in INTENT_LEXICON:
            n = sum(1 for tok in tokens if tok in t)
            if n:
                hits.append((intent, n))
        if not hits:
            return Intent.UNCLEAR, 0.0
        # First match in the declared precedence order wins, NOT the most matches.
        # A reply that both promises and opts out is an opt-out.
        for intent, tokens in INTENT_LEXICON:
            for got, n in hits:
                if got is intent:
                    return intent, min(1.0, 0.5 + 0.25 * n)
        return Intent.UNCLEAR, 0.0


@dataclass(frozen=True, slots=True)
class ParsedReply:
    promise: PromiseToPay
    #: True when the resolver produced a date outside the accepted horizon and the
    #: reply was downgraded rather than honoured.
    downgraded: bool = False
    detail: str = ""


def parse(
    text: str,
    *,
    event_id: EventId,
    customer_id: CustomerId,
    message_at: datetime,
    full_amount: Money | None = None,
    classifier: IntentClassifier | None = None,
) -> ParsedReply:
    """Free text -> `PromiseToPay`. Deterministic fallback to UNCLEAR, always."""
    classifier = classifier or LexicalIntent()
    message_at = ensure_ist(message_at)
    intent, confidence = classifier.classify(text)

    when, basis, downgraded, detail = None, "", False, ""
    if intent is Intent.PROMISE:
        res = resolve_date(text, message_at)
        when, basis = res.when, res.basis
        horizon = timedelta(days=int(cal("promise.max_horizon_days")))
        if when is not None and when - message_at > horizon:
            # A promise further out than the horizon is downgraded, not honoured.
            # Otherwise "agle saal" silently suppresses a customer for a year.
            intent, when, downgraded = Intent.UNCLEAR, None, True
            detail = f"resolved date beyond the {horizon.days}d horizon"
        elif when is None:
            # A promise with no date is still a promise, but it commits us to
            # nothing, so it must not suppress anything.
            detail = "promise with no resolvable date; no suppression"

    return ParsedReply(
        promise=PromiseToPay(
            event_id=event_id, customer_id=customer_id, intent=intent,
            raw_text=text, message_at=message_at, promised_at=when,
            promised_amount_paise=(resolve_amount(text, full_amount)
                                   if intent is Intent.PROMISE else None),
            confidence=confidence, resolver=basis or VERSION,
        ),
        downgraded=downgraded, detail=detail,
    )
