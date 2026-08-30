"""The gate interface, and the null gate that measures what the real one costs.

`NullPolicy` is not a stub. It is Arm D's measurement instrument and Arms A and B's
correct model: baselines are not gated agents, and the arm table's policy column
says "n/a" for both. Arm D is the SAME decider as Arm C with this gate in place of
the real one -- which is why the number it produces is the price of the gate rather
than the price of a different agent.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from src.core.enums import Decision
from src.core.types import (
    ActionProposal,
    Customer,
    EventHistory,
    FailureEvent,
    PolicyVerdict,
)


@runtime_checkable
class Gate(Protocol):
    """Pure. No I/O, no LLM, no clock read, no randomness."""

    name: str

    def evaluate(
        self,
        proposal: ActionProposal,
        event: FailureEvent,
        customer: Customer,
        history: EventHistory,
        now: datetime,
    ) -> PolicyVerdict: ...


class NullPolicy:
    """Always ALLOW. Records a verdict anyway, so I1 still holds for Arms A, B and D:
    every execution is preceded by a verdict whose effective proposal hash matches.
    A gate with a documented exception is not a gate."""

    name = "null.v1"

    def evaluate(
        self,
        proposal: ActionProposal,
        event: FailureEvent,
        customer: Customer,
        history: EventHistory,
        now: datetime,
    ) -> PolicyVerdict:
        return PolicyVerdict(
            decision=Decision.ALLOW, proposal=proposal,
            rules_evaluated=(), rules_fired=(),
            detail="no policy gate in this arm",
        )
