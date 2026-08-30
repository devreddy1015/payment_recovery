"""Audit sinks. Append-only, monotonically numbered, indexed by customer.

The customer index is not an optimisation detail: `project_history` is called once
per open case per day per arm per seed, so an unindexed linear scan over the whole
log is the difference between a 40-second eval and a 40-minute one.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Sequence

from src.core.types import AuditRecord, CustomerId

#: Records that concern every customer rather than one -- the downtime side-channel.
BROADCAST = CustomerId("*")


class MemorySink:
    """Session 1. Session 3 adds `JsonlSink`, which is this plus fsync and a file."""

    __slots__ = ("_records", "_by_customer", "_seq")

    def __init__(self) -> None:
        self._records: list[AuditRecord] = []
        self._by_customer: dict[str, list[AuditRecord]] = defaultdict(list)
        self._seq = 0

    def append(self, record: AuditRecord) -> None:
        self._records.append(record)
        self._by_customer[record.customer_id].append(record)

    def records(self) -> Sequence[AuditRecord]:
        return self._records

    def for_customer(self, customer_id: str) -> Sequence[AuditRecord]:
        """This customer's records plus the broadcast channel, in log order."""
        own = self._by_customer.get(customer_id, ())
        bcast = self._by_customer.get(BROADCAST, ())
        if not bcast:
            return own
        return sorted([*own, *bcast], key=lambda r: r.record_id)

    def next_record_id(self) -> str:
        self._seq += 1
        return f"rec_{self._seq:05d}"
