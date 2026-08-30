"""The metrics accumulator. Folded from the audit records, never from a side channel.

Token usage is accumulated from day one so that "cost per recovered rupee" is
answerable now rather than discovered at hour 45 to be unrepresentable.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Mapping, Sequence

from src.core.enums import Arm, Outcome, PaymentMethod, RecordType
from src.core.types import AuditRecord, Money


@dataclass(slots=True)
class RailMetrics:
    events: int = 0
    recovered_count: int = 0
    recovered_paise: int = 0
    at_risk_paise: int = 0
    contacts: int = 0
    debits: int = 0
    refusals: int = 0
    no_ops: int = 0
    opt_outs: int = 0
    spend_paise: int = 0
    breaches: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def contacts_per_recovery(self) -> float:
        return self.contacts / self.recovered_count if self.recovered_count else 0.0

    @property
    def recovery_rate(self) -> float:
        return self.recovered_count / self.events if self.events else 0.0


@dataclass(slots=True)
class ArmMetrics:
    arm: Arm
    seed: int
    by_rail: dict[str, RailMetrics] = field(default_factory=lambda: defaultdict(RailMetrics))

    @property
    def pooled(self) -> RailMetrics:
        out = RailMetrics()
        for m in self.by_rail.values():
            for f in ("events", "recovered_count", "recovered_paise", "at_risk_paise",
                      "contacts", "debits", "refusals", "no_ops", "opt_outs",
                      "spend_paise", "breaches", "input_tokens", "output_tokens"):
                setattr(out, f, getattr(out, f) + getattr(m, f))
        return out


def accumulate(records: Sequence[AuditRecord], arm: Arm, seed: int) -> ArmMetrics:
    """One fold. There is no parallel store, so this cannot disagree with `replay`."""
    m = ArmMetrics(arm=arm, seed=seed)
    for rec in records:
        p = rec.payload
        rail = str(p.get("method", ""))
        if not rail:
            continue
        r = m.by_rail[rail]
        if rec.record_type is RecordType.EVENT_OBSERVED and p.get("kind") == "failure":
            r.events += 1
            r.at_risk_paise += int(p.get("amount_paise", 0))
        elif rec.record_type is RecordType.EXECUTION:
            if p.get("is_contact"):
                r.contacts += 1
                r.spend_paise += int(p.get("cost_paise", 0))
            if p.get("is_money"):
                r.debits += 1
        elif rec.record_type is RecordType.REFUSAL:
            r.refusals += 1
        elif rec.record_type is RecordType.OUTCOME:
            outcome = Outcome(p["outcome"])
            if outcome is Outcome.RECOVERED:
                r.recovered_count += 1
                r.recovered_paise += int(p.get("recovered_paise", 0))
            elif outcome is Outcome.NO_OP_DUPLICATE:
                r.no_ops += 1
            elif outcome is Outcome.OPTED_OUT:
                r.opt_outs += 1
        if rec.usage:
            r.input_tokens += int(rec.usage.get("input_tokens", 0))
            r.output_tokens += int(rec.usage.get("output_tokens", 0))
    return m
