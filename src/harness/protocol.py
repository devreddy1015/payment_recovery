"""THE FROZEN INTERFACE. Written Session 0. Never changed.

Every arm implements `Decider`. The harness runs all five arms through an
IDENTICAL code path, so any difference in the reported numbers is a difference in
the decision, not a difference in the plumbing.

`decide` is side-effect free. It may not execute, may not write the log, may not
read a clock, may not construct an ExecutedAction, and -- enforced by the
import-linter contract in tests/arch/test_i9_sim_firewall.py -- may not import
anything under src/sim/.
"""

from __future__ import annotations

import random
from datetime import datetime
from typing import ClassVar, Protocol, Sequence, runtime_checkable

from src.core.enums import Arm
from src.core.types import (
    ActionProposal,
    AuditRecord,
    Customer,
    CustomerId,
    EventHistory,
    RevenueAtRiskEvent,
)


@runtime_checkable
class Decider(Protocol):
    """The one interface. Do not add a parameter to this signature."""

    arm: ClassVar[Arm]

    def decide(
        self,
        event: RevenueAtRiskEvent,   # discriminated union on .surface
        customer: Customer,
        history: EventHistory,       # a FOLD over the audit log, not a parallel store
        now: datetime,               # tz-aware Asia/Kolkata, INJECTED -- never read here
        rng: random.Random,          # harness-owned, seeded from (run_id, arm, event_id)
    ) -> list[ActionProposal]:       # [] means NO_ACTION
        ...


def project_history(
    log: Sequence[AuditRecord],
    customer_id: CustomerId,
    now: datetime,
) -> EventHistory:
    """The ONE fold from audit.jsonl to the policy engine's view of the past.

    Implemented in src/audit/projection.py (built Session 1, because the arms cannot
    read their own past without it; hardened for crash-resume in Session 3). Declared
    here so the signature is frozen alongside the protocol it serves.
    """
    from src.audit.projection import project_history as _impl

    return _impl(log, customer_id, now)
