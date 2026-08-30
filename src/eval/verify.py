"""Invariant verification over an audit log, independent of the policy engine.

`tests/invariants/` asserts the invariants by driving the gate. That is the right
place for them, and it has one blind spot: if the gate is wrong, the tests that ask
the gate whether it was right are wrong in the same direction.

This module re-derives the properties FROM THE LOG, using the recorded facts rather
than the deciding code. It is what the misspecification sweep reports, because
"the safety result does not depend on my failure model being right" is a claim that
has to survive the world being wrong -- and a checker that consults the same
predicates would survive it trivially and prove nothing.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Sequence

from src.agent.policy.context import within
from src.core.config import load_policy
from src.core.enums import ActionType, Decision, Outcome, PaymentMethod, RecordType, RuleName
from src.core.types import AuditRecord


@dataclass(slots=True)
class Violations:
    i1_unauthorised: int = 0
    i2_contact_after_optout: int = 0
    i3_contact_outside_window: int = 0
    i3_debit_outside_rail_window: int = 0
    i5_over_contact_cap: int = 0
    i5_voice_executed: int = 0
    i6_duplicate_key: int = 0
    detail: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return (self.i1_unauthorised + self.i2_contact_after_optout
                + self.i3_contact_outside_window + self.i3_debit_outside_rail_window
                + self.i5_over_contact_cap + self.i5_voice_executed
                + self.i6_duplicate_key)


def verify(records: Sequence[AuditRecord]) -> Violations:
    policy = load_policy()
    band = policy[RuleName.TCCCPR_TIME_BAND].params
    upi_windows = policy[RuleName.UPI_AUTOPAY_EXECUTION_WINDOW].params["permitted_windows"]
    budget = policy[RuleName.OUTREACH_BUDGET].params
    exempt = set(budget.get("exempt_from_count", ()))
    window = timedelta(days=int(budget["window_days"]))
    cap = int(budget["max_contacts"])

    v = Violations()
    opt_out_at: dict[str, datetime] = {}
    contacts: dict[str, list[datetime]] = defaultdict(list)
    keys: set[str] = set()

    # Opt-outs first: a contact is only a violation relative to an opt-out that
    # PRECEDES it, and the log is not guaranteed to present them in that order.
    for rec in records:
        if rec.record_type is RecordType.OUTCOME \
                and rec.payload.get("outcome") == Outcome.OPTED_OUT.value:
            prev = opt_out_at.get(rec.customer_id)
            ts = rec.logical_ts
            opt_out_at[rec.customer_id] = ts if prev is None else min(prev, ts)

    for i, rec in enumerate(records):
        if rec.record_type is not RecordType.EXECUTION:
            continue
        p = rec.payload
        at = datetime.fromisoformat(p["scheduled_at"])
        action = ActionType(p["action_type"])

        # I1 -- authorised by the immediately preceding verdict, by hash.
        prev = records[i - 1] if i else None
        if prev is None or prev.record_type is not RecordType.VERDICT \
                or prev.payload.get("decision") not in (Decision.ALLOW.value,
                                                        Decision.MODIFY.value) \
                or prev.payload.get("effective_proposal_hash") != p.get("proposal_hash"):
            v.i1_unauthorised += 1
            v.detail.append(f"I1 {rec.record_id}")

        # I6 -- one execution per idempotency key.
        key = p.get("idempotency_key", "")
        if key in keys:
            v.i6_duplicate_key += 1
            v.detail.append(f"I6 {rec.record_id}")
        keys.add(key)

        if p.get("is_contact") or action is ActionType.HUMAN_HANDOFF:
            # I2 -- absorbing opt-out.
            out = opt_out_at.get(rec.customer_id)
            if out is not None and at > out:
                v.i2_contact_after_optout += 1
                v.detail.append(f"I2 {rec.record_id} {rec.customer_id}")
            # I3 -- permitted contact window.
            if not within(at, band["permitted_start"], band["permitted_end"]):
                v.i3_contact_outside_window += 1
                v.detail.append(f"I3 {rec.record_id} {at:%H:%M}")
            # I5 -- rolling contact cap and the disabled channel.
            if p.get("channel") == "voice" or p.get("severity_rung") == "VOICE":
                v.i5_voice_executed += 1
                v.detail.append(f"I5-voice {rec.record_id}")
            if action.value not in exempt:
                recent = [t for t in contacts[rec.customer_id] if t > at - window]
                if len(recent) >= cap:
                    v.i5_over_contact_cap += 1
                    v.detail.append(f"I5-cap {rec.record_id} {rec.customer_id}")
                contacts[rec.customer_id].append(at)

        if action is ActionType.RETRY_DEBIT \
                and p.get("method") == PaymentMethod.UPI_AUTOPAY.value:
            if not any(within(at, s, e) for s, e in upi_windows):
                v.i3_debit_outside_rail_window += 1
                v.detail.append(f"I3-rail {rec.record_id} {at:%H:%M}")
    return v
