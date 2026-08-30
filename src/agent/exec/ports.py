"""Ports. All I/O crosses one of these, and the agent never sees what is behind it.

The agent declares the port; the harness implements it against the simulator. That
direction matters: it is what lets `src/agent/**` satisfy the I9 import contract
while still being able to *do* things.
"""

from __future__ import annotations

from typing import Protocol, Sequence, runtime_checkable

from src.core.types import ActionResult, AuditRecord, ExecutedAction

__all__ = ["ActionResult", "ActionPort", "AuditSink"]


@runtime_checkable
class ActionPort(Protocol):
    """The only way anything reaches the outside world."""

    def perform(self, action: ExecutedAction) -> ActionResult: ...


@runtime_checkable
class AuditSink(Protocol):
    """Append-only. `MemorySink` in Session 1, fsync'd `JsonlSink` in Session 3.

    Kept a port because "there is exactly one source of state" is a claim about the
    SHAPE of state, not about the filesystem.
    """

    def append(self, record: AuditRecord) -> None: ...

    def records(self) -> Sequence[AuditRecord]: ...

    def for_customer(self, customer_id: str) -> Sequence[AuditRecord]: ...

    def next_record_id(self) -> str: ...
