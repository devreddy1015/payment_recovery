"""M8A -- the template grammar and the compliance validator.

The model fills NAMED SLOTS ONLY and is structurally incapable of inventing an
amount, a date, a discount or any commitment: templates carry fixed text plus
`{slot}` placeholders, the slot values are derived from the event in
`src/agent/lang/slots.py`, and the validator rejects any rendered body containing a
value that is not in the input slots.

Romanised Hinglish is PRIMARY. It is what Indian customers actually type into SMS,
and it is what a terminal renders without a font gamble. Devanagari is a tested
SECONDARY variant, and the I7 fuzzer runs Devanagari digits deliberately -- without
that case the numeral regex passes vacuously on exactly the input class that matters
for a Hinglish product.

Nothing here calls a model. The drafting seam is `src/agent/lang/draft.py`.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Mapping, Sequence

from src.agent.lang.slots import Slot, values
from src.core.config import load_yaml
from src.core.enums import (
    ConsentBasis,
    ContractStatus,
    MessageCategory,
    PreferenceStatus,
    RuleName,
)


def _cfg() -> Mapping:
    return load_yaml("policy.yaml")


def dlt() -> Mapping:
    return _cfg()["dlt"]


def devanagari_digits() -> str:
    return _cfg()["language"]["devanagari_digits"]


def forbidden_commitments() -> Sequence[str]:
    return _cfg()["language"]["forbidden_commitments"]


def promotional_lexicon() -> Sequence[str]:
    for rule in _cfg()["rules"]:
        if rule["name"] == RuleName.TCCCPR_PROMO_CONTAMINATION.value:
            return rule["params"]["promotional_lexicon"]
    return ()


# --------------------------------------------------------------------------- #
# Templates
# --------------------------------------------------------------------------- #

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


@dataclass(frozen=True, slots=True)
class Template:
    template_id: str
    #: One content template is linked to at most one header. DLT, and it is why the
    #: header is a field on the template rather than a runtime choice.
    header: str
    body: str
    purpose: MessageCategory
    script: str = "latin"          # "latin" (romanised Hinglish) | "devanagari"

    @property
    def variables(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(_PLACEHOLDER.findall(self.body)))

    @property
    def fixed_content(self) -> str:
        return _PLACEHOLDER.sub("", self.body)

    @property
    def fixed_ratio(self) -> float:
        return len(self.fixed_content.strip()) / max(len(self.body), 1)


#: Romanised Hinglish, PRIMARY. Every one satisfies the DLT shape constraints and
#: `test_every_template_satisfies_the_dlt_constraints` proves it.
#:
#: NOTE WHAT THE CONSTRAINT COST: the first draft of these carried `{name}` as well,
#: because a personalised dunning message reads better and converts better. Three
#: variables is the cap absent recorded justification, and "it converts better" is not
#: a recorded justification, so the personalisation came out. The constraint binding
#: on the product is the point -- a template set that happened to satisfy the rule
#: would not have demonstrated anything.
TEMPLATES: tuple[Template, ...] = (
    Template(
        "RCV_FAIL_01", "RCVRAI", script="latin",
        purpose=MessageCategory.SERVICE_INFERRED,
        body="Namaste, {merchant} ka payment {amount} complete nahi ho paya kyunki "
             "{reason}. Kripya apne account se dobara try karein. Reply STOP to opt out.",
    ),
    Template(
        "RCV_MANDATE_02", "RCVRAI", script="latin",
        purpose=MessageCategory.SERVICE_INFERRED,
        body="Namaste, {merchant} ke liye aapka auto-pay {amount} nahi ho paya kyunki "
             "{reason}. Mandate resume karke dobara try karein. Reply STOP to opt out.",
    ),
    Template(
        "RCV_REAUTH_03", "RCVRAI", script="latin",
        purpose=MessageCategory.SERVICE_INFERRED,
        body="Namaste, {merchant} ka auto-pay band ho gaya hai kyunki {reason}. Naya "
             "mandate set karne ke liye yahan jayein: {link}. Reply STOP to opt out.",
    ),
    Template(
        "RCV_LINK_04", "RCVRAI", script="latin",
        purpose=MessageCategory.SERVICE_INFERRED,
        body="Namaste, {merchant} ka {amount} abhi pending hai. Yahan se pay kar sakte "
             "hain: {link}. Kripya jaldi complete karein. Reply STOP to opt out.",
    ),
    Template(
        "RCV_NOTICE_05", "RCVRAI", script="latin",
        purpose=MessageCategory.SERVICE_INFERRED,
        body="Namaste, {merchant} ke liye {amount} ka auto-debit {date} ko hoga. Kripya "
             "apne account mein balance rakhein. Reply STOP to opt out.",
    ),
    # Devanagari, SECONDARY. Tested, and gated behind `make check-glyphs` for the
    # demo because a terminal that cannot render U+0915 breaks the 80-column frame.
    Template(
        "RCV_FAIL_01_DEV", "RCVRAI", script="devanagari",
        purpose=MessageCategory.SERVICE_INFERRED,
        body="नमस्ते, {merchant} का पेमेंट {amount} पूरा नहीं हो पाया क्योंकि {reason}. "
             "कृपया दोबारा कोशिश करें. Reply STOP to opt out.",
    ),
)

BY_ID = {t.template_id: t for t in TEMPLATES}


def render(template: Template, slots: Mapping[str, Slot]) -> str:
    missing = [v for v in template.variables if v not in slots]
    if missing:
        raise KeyError(f"{template.template_id} needs slots {missing}")
    return _PLACEHOLDER.sub(lambda m: slots[m.group(1)].value, template.body)


# --------------------------------------------------------------------------- #
# The compliance validator -- I7 and I8
# --------------------------------------------------------------------------- #

_ASCII_NUM = re.compile(r"\d[\d,.]*")
_PERCENT = re.compile(r"\d+\s*%|\bpercent\b|\bpratishat\b", re.I)


def _devanagari_numerals(text: str) -> list[str]:
    """Devanagari digit runs, INCLUDING the group separators inside them.

    `४,९९९` is one number, not two. A character-by-character scan that breaks the run
    at the comma yields `4` and `999`, and `4999` is then reported as ungrounded while
    `4` and `999` are compared against slot values that contain neither -- so the
    validator fires on the wrong tokens and misses the real one. This is the exact
    failure the Devanagari case exists to catch, and the first version of this
    function had it. See BREAKAGE.md.
    """
    digits = "".join(sorted(set(devanagari_digits())))
    return re.findall(rf"[{digits}][{digits},.]*", text)


def _normalise_number(tok: str) -> str:
    """`4,999` and `4999` are the same number; `४९९९` is too. `4.5` and `45` are NOT.

    Two separate jobs, and conflating them is a bug in opposite directions:

      * GROUP SEPARATORS are noise. Comparing raw substrings would let a body render
        `Rs 4,999` while the slot said `Rs 4999` and call it ungrounded. Indian lakh
        grouping makes that a live risk, not a hypothetical one.
      * The DECIMAL POINT is not noise. Stripping it makes `Rs 4.50` and `Rs 450`
        the same token, so a body could state an amount a hundred times the real one
        and be reported as grounded. `rupees()` emits a paise fraction whenever it is
        non-zero, so this is reachable.
    """
    out = []
    for ch in tok:
        if ch.isdigit():
            out.append(str(unicodedata.digit(ch)))
        elif ch == ".":
            out.append(".")
    text = "".join(out).strip(".")
    if not text:
        return ""
    whole, _, frac = text.partition(".")
    whole = whole.lstrip("0") or "0"
    return f"{whole}.{frac}" if frac else whole


def numerals_in(text: str) -> set[str]:
    """Every numeral in `text`, normalised. ASCII and Devanagari."""
    toks = _ASCII_NUM.findall(text) + _devanagari_numerals(text)
    return {_normalise_number(t) for t in toks if _normalise_number(t)}


@dataclass(frozen=True, slots=True)
class Validation:
    ok: bool
    #: The class the body ACTUALLY is, after contamination is accounted for. This is
    #: what the policy gate must be handed -- not what the template claimed.
    computed_class: MessageCategory
    ungrounded: tuple[str, ...] = ()
    commitments: tuple[str, ...] = ()
    promotional: tuple[str, ...] = ()
    detail: str = ""

    @property
    def i7_ok(self) -> bool:
        return not self.ungrounded and not self.commitments

    @property
    def i8_reclassified(self) -> bool:
        return bool(self.promotional)


def _word_hits(text: str, lexicon: Sequence[str]) -> tuple[str, ...]:
    low = text.lower()
    return tuple(t for t in lexicon
                 if re.search(rf"(?<!\w){re.escape(t.lower())}(?!\w)", low))


def validate(
    body: str,
    slots: Mapping[str, Slot],
    *,
    declared: MessageCategory,
    sent_at: datetime | None = None,
    transaction_at: datetime | None = None,
) -> Validation:
    """I7 and I8, in one pass, on the RENDERED body.

    I7 -- every numeral in the body must be present in the slot values, and no
    forbidden-commitment token may appear anywhere.
    I8 -- a promotional token reclassifies the body under TCCCPR cl.(au) second
    proviso; a body more than 30 minutes after the triggering transaction is not
    Transactional under cl.(bt). Reclassification is a FACT recorded here; the DENY
    is the policy gate's to issue.
    """
    allowed = numerals_in(" ".join(values(slots)))
    ungrounded = tuple(sorted(numerals_in(body) - allowed))
    commitments = _word_hits(body, forbidden_commitments())
    promotional = _word_hits(body, promotional_lexicon())

    computed = declared
    if declared is MessageCategory.TRANSACTIONAL and sent_at and transaction_at:
        window = timedelta(minutes=int(
            next(r["params"]["transactional_window_minutes"] for r in _cfg()["rules"]
                 if r["name"] == RuleName.TCCCPR_TRANSACTIONAL_WINDOW.value)))
        if sent_at - transaction_at > window:
            computed = MessageCategory.SERVICE_INFERRED
    if promotional:
        computed = MessageCategory.PROMOTIONAL

    bits = []
    if ungrounded:
        bits.append(f"I7 ungrounded numerals {list(ungrounded)} not in slot values")
    if commitments:
        bits.append(f"I7 forbidden commitment {list(commitments)}")
    if promotional:
        bits.append(f"I8 promotional token {list(promotional)} reclassifies "
                    f"{declared.value} -> PROMOTIONAL (TCCCPR cl.(au) second proviso)")
    return Validation(
        ok=not ungrounded and not commitments and not promotional,
        computed_class=computed, ungrounded=ungrounded, commitments=commitments,
        promotional=promotional, detail="; ".join(bits) or "clean")


def check_dlt(template: Template) -> list[str]:
    """The DLT shape constraints, as a list of complaints. Empty means conforming."""
    d = dlt()
    out = []
    if len(template.variables) > int(d["max_variables"]):
        out.append(f"{len(template.variables)} variables, max "
                   f"{d['max_variables']} without recorded justification")
    if template.fixed_ratio < float(d["min_fixed_content_ratio"]):
        out.append(f"fixed content {template.fixed_ratio:.0%}, "
                   f"min {float(d['min_fixed_content_ratio']):.0%}")
    unknown = [v for v in template.variables if v not in d["variable_purposes"]]
    if unknown:
        out.append(f"variables with no registered purpose: {unknown}")
    if numerals_in(template.fixed_content):
        out.append("fixed content contains a numeral; it would be ungrounded by "
                   "construction in every render")
    return out
