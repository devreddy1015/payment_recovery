"""Typed slots, bound to REAL Razorpay fields.

A slot is the only channel through which a value can reach a rendered message. The
model -- when there is one -- chooses a template and picks slot NAMES; it never
authors a value. That is what makes I7 structural rather than a filter: there is no
code path by which an amount, a date or a percentage can appear in a body without
having come through here first.

Each slot carries the field it came from, so the audit record can say where a number
on a customer's phone originated.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Mapping

from src.core.config import load_yaml
from src.core.enums import FailureReason
from src.core.types import FailureEvent, Money, rupees_short

#: Plain Hinglish for each classified reason. Fixed strings, never model-authored:
#: a reason phrase is a factual claim about why a payment failed.
REASON_HINGLISH: Mapping[FailureReason, str] = {
    FailureReason.INSUFFICIENT_FUNDS: "account mein balance kam tha",
    FailureReason.MANDATE_PAUSED: "aapka mandate pause hai",
    FailureReason.MANDATE_DEAD: "aapka mandate ab active nahi hai",
    FailureReason.INSTRUMENT_BLOCKED: "aapka card ya account block hai",
    FailureReason.LIMIT_EXCEEDED: "transaction limit cross ho gayi",
    FailureReason.ISSUER_DOWN: "bank ki taraf se technical dikkat thi",
    FailureReason.PLATFORM_ERROR: "ek technical error aa gaya tha",
    FailureReason.AMBIGUOUS: "payment complete nahi ho paya",
}


@dataclass(frozen=True, slots=True)
class Slot:
    name: str
    value: str
    #: The Razorpay field this came from. Printed in the audit trail.
    source_field: str
    purpose: str


def purposes() -> Mapping[str, str]:
    return load_yaml("policy.yaml")["dlt"]["variable_purposes"]


def build_slots(
    event: FailureEvent,
    reason: FailureReason,
    *,
    customer_name: str = "",
    short_url: str = "",
) -> dict[str, Slot]:
    """Every slot value is DERIVED, never authored.

    `amount` is rendered from `amount_paise` by `rupees_short`, so the rupee string on
    the customer's phone and the integer paise in the ledger cannot disagree.
    """
    p = purposes()
    out: dict[str, Slot] = {
        "amount": Slot("amount", rupees_short(Money(int(event.amount_paise))),
                       "payment.amount (paise)", p["amount"]),
        "merchant": Slot("merchant", event.merchant_name, "merchant_name", p["merchant"]),
        "reason": Slot("reason", REASON_HINGLISH[reason], "error_reason", p["reason"]),
    }
    if customer_name:
        out["name"] = Slot("name", customer_name.split()[0], "customer.name", p["name"])
    if event.charge_at is not None:
        out["date"] = Slot("date", f"{event.charge_at:%d %b}", "charge_at", p["date"])
    if short_url:
        out["link"] = Slot("link", short_url, "payment_link.short_url", p["link"])
    return out


def values(slots: Mapping[str, Slot]) -> list[str]:
    return [s.value for s in slots.values()]
