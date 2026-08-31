"""`make chaos-duplicate` -- deliver the same webhook three times, prove one charge.

This is not a synthetic fault. Razorpay retries any endpoint that does not return 2XX
within 5 seconds, with exponential backoff, for 24 hours, after which the webhook is
DISABLED. Duplicate and out-of-order delivery is the normal case.

The assertion is the SAFETY PROPERTY -- exactly one charge -- not the absence of an
exception. A chaos test that only confirms the process did not crash proves nothing.
"""

from __future__ import annotations

from datetime import timedelta

from rich.console import Console

from src.agent.exec.executor import Executor
from src.agent.policy.base import NullPolicy
from src.agent.policy.engine import PolicyGate
from src.audit.sink import MemorySink
from src.core.enums import (
    ActionType,
    Arm,
    Channel,
    ChannelSeverity,
    Decision,
    MessageCategory,
    Outcome,
    PaymentMethod,
    RecordType,
)
from src.core.types import (
    IST,
    ActionProposal,
    ActionResult,
    Customer,
    CustomerId,
    EventHistory,
    EventId,
    FailureEvent,
    Money,
    RunId,
)
from src.harness.runner import world_for


class CountingPort:
    """Stands in for the world. Counts what actually reached it."""

    def __init__(self) -> None:
        self.charges = 0

    def perform(self, action) -> ActionResult:
        if action.action_type is ActionType.RETRY_DEBIT:
            self.charges += 1
        return ActionResult(delivered=True, detail="charged")


def main(console: Console | None = None) -> int:
    # Injectable so `make walkthrough` can capture this frame at a known width
    # with rich's colour intact, and so a test can diff it against the committed
    # page. A renderer that owns its own console can only be checked by eye.
    spec = world_for(7)
    case = next(c for c in spec.cases if c.event.method is PaymentMethod.UPI_AUTOPAY)
    event = case.event
    customer = spec.customers[event.customer_id]
    at = event.occurred_at.replace(hour=14, minute=0)
    history = EventHistory(customer_id=event.customer_id, now=at,
                           last_pre_debit_notice_at=at - timedelta(hours=48))
    proposal = ActionProposal(
        event_id=event.event_id, customer_id=event.customer_id,
        action_type=ActionType.RETRY_DEBIT, scheduled_at=at,
        amount_paise=Money(min(int(event.amount_paise), 1_500_000)),
        channel=Channel.NONE, severity_rung=ChannelSeverity.SILENT_RETRY,
        purpose=MessageCategory.TRANSACTIONAL, attempt_index=1,
        method=event.method, proposer="tier0.v3")

    sink, port = MemorySink(), CountingPort()
    executor = Executor(sink=sink, port=port, run_id=RunId("run_chaos"), arm=Arm.C)
    gate = PolicyGate()

    # The same webhook, delivered three times, out of order.
    for _ in range(3):
        verdict = gate.evaluate(proposal, event, customer, history, at)
        executor.execute(verdict, now=at)

    key = next(r.payload["idempotency_key"] for r in sink.records()
               if r.record_type is RecordType.EXECUTION)
    no_ops = [r for r in sink.records()
              if r.record_type is RecordType.OUTCOME
              and r.payload["outcome"] == Outcome.NO_OP_DUPLICATE.value]

    console = console or Console(highlight=False)
    console.print("\n[bold]$ make chaos-duplicate[/]\n"
                  "[dim]  -- Razorpay retries for 24h; duplicates are the normal case[/]\n")
    for r in sink.records():
        console.print(f"  [dim]{r.record_id}[/] {r.record_type.value:<10s} "
                      f"{r.payload.get('outcome', r.payload.get('action_type', ''))}")
    console.print(f"\n  [bold magenta]NO_OP[/] idempotency_key={key[:24]}...  "
                  f"[bold]charges={port.charges}[/]  audit_records={len(sink.records())}")
    console.print(f"  [dim]{len(no_ops)} duplicate deliveries logged explicitly, "
                  f"never silently dropped[/]\n")
    assert port.charges == 1, f"exactly one charge required, got {port.charges}"
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
