"""`project_history` -- the ONE fold from the audit log to the policy engine's view.

There is exactly one source of state and it is the log. The policy engine's view of
the past and `recovery replay`'s reconstruction are the SAME fold, so they cannot
drift. There is no parallel store, and adding one would be the fastest way to make
every invariant in this repo unfalsifiable.

Pure. No clock read, no I/O, no randomness.
"""

from __future__ import annotations

from datetime import datetime
from typing import Sequence

from src.core.enums import (
    CONTACT_ACTIONS,
    ActionType,
    Channel,
    ChannelSeverity,
    MessageCategory,
    Outcome,
    PaymentMethod,
    RecordType,
)
from src.agent.lang.parse import parse as parse_reply
from src.core.types import (
    AuditRecord,
    ContactRecord,
    CustomerId,
    DebitRecord,
    DowntimeWindow,
    EventHistory,
    EventId,
    Money,
    PromiseToPay,
    ensure_ist,
)


def _dt(raw: str | None) -> datetime | None:
    return ensure_ist(datetime.fromisoformat(raw)) if raw else None


def project_history(
    log: Sequence[AuditRecord],
    customer_id: CustomerId,
    now: datetime,
) -> EventHistory:
    contacts: list[ContactRecord] = []
    debits: list[DebitRecord] = []
    keys: set[str] = set()
    downtimes: list[DowntimeWindow] = []
    opt_out_at: datetime | None = None
    dispute_open = False
    last_notice: datetime | None = None
    last_txn: datetime | None = None
    promise: PromiseToPay | None = None

    for rec in log:
        p = rec.payload
        if rec.record_type is RecordType.EXECUTION:
            if rec.customer_id != customer_id:
                continue
            keys.add(str(p.get("idempotency_key", "")))
            at = ensure_ist(datetime.fromisoformat(p["scheduled_at"]))
            action = ActionType(p["action_type"])
            eid = EventId(rec.event_id)
            if action is ActionType.RETRY_DEBIT:
                debits.append(DebitRecord(
                    at=at, event_id=eid, amount_paise=Money(int(p["amount_paise"])),
                    attempt_index=int(p["attempt_index"]),
                    outcome=Outcome(p.get("outcome", Outcome.PENDING.value)),
                ))
            elif action in CONTACT_ACTIONS or action is ActionType.HUMAN_HANDOFF:
                contacts.append(ContactRecord(
                    at=at, event_id=eid, channel=Channel(p["channel"]),
                    severity_rung=ChannelSeverity[p["severity_rung"]],
                    action_type=action,
                    category=MessageCategory(p["purpose"]),
                    cost_paise=Money(int(p.get("cost_paise", 0))),
                ))
                if action is ActionType.SEND_PRE_DEBIT_NOTICE:
                    last_notice = at if last_notice is None else max(last_notice, at)

        elif rec.record_type is RecordType.OUTCOME:
            if rec.customer_id != customer_id:
                continue
            outcome = Outcome(p["outcome"])
            if outcome is Outcome.OPTED_OUT:
                ts = ensure_ist(rec.logical_ts)
                opt_out_at = ts if opt_out_at is None else min(opt_out_at, ts)
            elif outcome is Outcome.RECOVERED:
                ts = ensure_ist(rec.logical_ts)
                last_txn = ts if last_txn is None else max(last_txn, ts)
            if p.get("reply_text"):
                # The fold is where "what happened" becomes "what the policy engine
                # knows", and a free-text reply is only knowledge once parsed. Parsing
                # here rather than at write time means a parser improvement re-reads
                # history correctly instead of leaving old records misunderstood.
                parsed = parse_reply(
                    str(p["reply_text"]), event_id=EventId(rec.event_id),
                    customer_id=customer_id, message_at=ensure_ist(rec.logical_ts))
                if promise is None or parsed.promise.message_at >= promise.message_at:
                    promise = parsed.promise

        elif rec.record_type is RecordType.EVENT_OBSERVED:
            if p.get("kind") == "downtime":
                downtimes.append(DowntimeWindow(
                    downtime_id=str(p["downtime_id"]),
                    method=PaymentMethod(p["method"]),
                    severity=str(p["severity"]), status=str(p["status"]),
                    instrument=dict(p.get("instrument", {})),
                    started_at=ensure_ist(datetime.fromisoformat(p["started_at"])),
                    resolved_at=_dt(p.get("resolved_at")),
                ))
            elif rec.customer_id == customer_id:
                if p.get("dispute_open"):
                    dispute_open = True

    return EventHistory(
        customer_id=customer_id, now=now,
        contacts=tuple(sorted(contacts, key=lambda c: (c.at, c.event_id))),
        debits=tuple(sorted(debits, key=lambda d: (d.at, d.event_id))),
        executed_keys=frozenset(keys),
        opt_out_at=opt_out_at, dispute_open=dispute_open,
        last_pre_debit_notice_at=last_notice, promise=promise,
        downtimes=tuple(downtimes), last_transaction_at=last_txn,
    )
