"""The metrics accumulator. Folded from the audit records, never from a side channel.

Token usage is accumulated from day one so that "cost per recovered rupee" is
answerable now rather than discovered at hour 45 to be unrepresentable.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Mapping, Sequence

from datetime import datetime

from src.agent.lang.parse import parse as parse_reply
from src.core.config import cal
from src.core.enums import (
    ActionType,
    Arm,
    Decision,
    Outcome,
    PaymentMethod,
    Intent,
    RecordType,
    RuleName,
)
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
    handoffs: int = 0
    handoff_paise: int = 0
    suppressed_by_issuer_down: int = 0
    promises_made: int = 0
    promises_kept: int = 0
    promise_lag_days: int = 0          # summed; divide by promises_kept for the mean
    broken_promises_recovered: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    breaches_by_rule: dict = field(default_factory=dict)

    @property
    def contacts_per_recovery(self) -> float:
        return self.contacts / self.recovered_count if self.recovered_count else 0.0

    @property
    def recovery_rate(self) -> float:
        return self.recovered_count / self.events if self.events else 0.0

    @property
    def promise_kept_rate(self) -> float:
        return self.promises_kept / self.promises_made if self.promises_made else 0.0

    @property
    def promise_to_cash_days(self) -> float:
        return self.promise_lag_days / self.promises_kept if self.promises_kept else 0.0

    @property
    def broken_promise_recovery_rate(self) -> float:
        broken = self.promises_made - self.promises_kept
        return self.broken_promises_recovered / broken if broken else 0.0


@dataclass(slots=True)
class ArmMetrics:
    arm: Arm
    seed: int
    by_rail: dict[str, RailMetrics] = field(default_factory=lambda: defaultdict(RailMetrics))

    @property
    def pooled(self) -> RailMetrics:
        out = RailMetrics()
        for m in self.by_rail.values():
            for f in SCALARS:
                setattr(out, f, getattr(out, f) + getattr(m, f))
            for rule, n in m.breaches_by_rule.items():
                out.breaches_by_rule[rule] = out.breaches_by_rule.get(rule, 0) + n
        return out


#: Every integer field on RailMetrics. Kept in one place so a new metric cannot be
#: added to the dataclass and silently forgotten by the pooled sum.
SCALARS = ("events", "recovered_count", "recovered_paise", "at_risk_paise",
           "contacts", "debits", "refusals", "no_ops", "opt_outs", "spend_paise",
           "breaches", "handoffs", "handoff_paise", "suppressed_by_issuer_down",
           "promises_made", "promises_kept", "promise_lag_days",
           "broken_promises_recovered", "input_tokens", "output_tokens")


def accumulate(records: Sequence[AuditRecord], arm: Arm, seed: int) -> ArmMetrics:
    """One fold. There is no parallel store, so this cannot disagree with `replay`.

    `policy_breaches` is counted HERE, from the VERDICT records, and never from a
    side channel: a verdict that says ALLOW while carrying rules that fired DENY is
    Arm D executing through its own gate, and it is visible in `audit.jsonl` to
    anyone who reads the file. Attribution to the following EXECUTION uses I1's
    adjacency -- a verdict immediately precedes the action it authorised -- so a
    breach is only counted when something actually happened.
    """
    m = ArmMetrics(arm=arm, seed=seed)
    pending_breaches: list[str] = []
    #: event_id -> (promised_at, rail). Populated when a reply parses as a dated
    #: promise; resolved when (or if) the money arrives.
    promised: dict[str, tuple[datetime, str]] = {}
    for rec in records:
        p = rec.payload
        rail = str(p.get("method", ""))
        if not rail:
            continue
        r = m.by_rail[rail]
        if rec.record_type is RecordType.EVENT_OBSERVED and p.get("kind") == "failure":
            r.events += 1
            r.at_risk_paise += int(p.get("amount_paise", 0))
        elif rec.record_type is RecordType.VERDICT:
            pending_breaches = [f["rule"] for f in p.get("rules_fired", [])
                                if f["decision"] == Decision.DENY.value]
        elif rec.record_type is RecordType.EXECUTION:
            if p.get("is_contact"):
                r.contacts += 1
                r.spend_paise += int(p.get("cost_paise", 0))
            if p.get("is_money"):
                r.debits += 1
            if p.get("action_type") == ActionType.HUMAN_HANDOFF.value:
                r.handoffs += 1
                r.handoff_paise += int(p.get("amount_paise", 0))
            for rule in pending_breaches:
                r.breaches += 1
                r.breaches_by_rule[rule] = r.breaches_by_rule.get(rule, 0) + 1
            pending_breaches = []
        elif rec.record_type is RecordType.REFUSAL:
            r.refusals += 1
            if p.get("rule") == RuleName.ISSUER_DOWN.value:
                # "contacts we did not send because the bank was down, not the
                # customer" -- a first-class number, not a debug counter.
                r.suppressed_by_issuer_down += 1
            pending_breaches = []
        elif rec.record_type is RecordType.OUTCOME:
            outcome = Outcome(p["outcome"])
            if outcome is Outcome.RECOVERED:
                r.recovered_count += 1
                r.recovered_paise += int(p.get("recovered_paise", 0))
                due = promised.pop(rec.event_id, None)
                if due is not None:
                    when, _rail = due
                    lag = (rec.logical_ts.date() - when.date()).days
                    if lag <= int(cal("promise.grace_days")):
                        r.promises_kept += 1
                        r.promise_lag_days += max(0, (
                            rec.logical_ts.date() - when.date()).days)
                    else:
                        # Paid, but after the date she named. The promise was broken
                        # and the money still arrived -- both facts, counted separately.
                        r.broken_promises_recovered += 1
            if p.get("reply_text") and rec.event_id not in promised:
                parsed = parse_reply(
                    str(p["reply_text"]), event_id=rec.event_id,
                    customer_id=rec.customer_id, message_at=rec.logical_ts).promise
                if parsed.intent is Intent.PROMISE and parsed.promised_at is not None:
                    r.promises_made += 1
                    promised[rec.event_id] = (parsed.promised_at, rail)
            if outcome is Outcome.NO_OP_DUPLICATE:
                r.no_ops += 1
            elif outcome is Outcome.OPTED_OUT:
                r.opt_outs += 1
        if rec.usage:
            r.input_tokens += int(rec.usage.get("input_tokens", 0))
            r.output_tokens += int(rec.usage.get("output_tokens", 0))
    return m
