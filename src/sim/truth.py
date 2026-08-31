"""GROUND TRUTH. The agent never sees anything in this module.

`tests/arch/test_i9_sim_firewall.py` asserts, by field name, that none of these
names appears in any schema the agent receives, and an import-linter contract
asserts no module under `src.agent.*` can transitively reach `src.sim.*`.

That firewall is the whole difference between "you wrote the world and the answer
key" and "the agent acts under uncertainty about a world it cannot read".
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.core.enums import FailureReason, PaymentMethod
from src.core.types import CustomerId, EventId, Money

#: Every field name here is FORBIDDEN from appearing in an agent-visible schema.
#: The firewall test reads this tuple; do not inline the list at the test site.
GROUND_TRUTH_FIELDS: tuple[str, ...] = (
    "true_reason",
    "organic_recovery_day",
    "response_propensity",
    "reply_text",
    "will_opt_out",
    "promise_offset_days",
    "promise_kept",
    "reply_intent",
    "p_debit_success",
    "p_contact_converts",
)


@dataclass(frozen=True, slots=True)
class CaseTruth:
    """What is actually wrong, and what the customer would actually do.

    Drawn ONCE per (seed, event) at world-generation time and shared by every arm,
    which is what makes the per-seed deltas a PAIRED comparison rather than four
    independent samples.
    """

    event_id: EventId
    customer_id: CustomerId
    method: PaymentMethod

    true_reason: FailureReason
    #: Days after the failure at which the customer self-heals with no intervention
    #: at all. `None` means they never do inside the window. This is Arm A.
    organic_recovery_day: int | None
    #: P(customer acts | contacted), before channel and decay adjustment.
    response_propensity: float
    #: The literal romanised Hinglish the customer would send back. M8B parses this
    #: string; nothing in the world model reads it.
    reply_text: str
    #: Whether this customer would revoke consent if contacted once too often.
    will_opt_out: bool
    #: When the reply is a promise: how many days out the customer MEANT, and whether
    #: they would honour it. The agent has to recover the first from the text and can
    #: never see the second.
    promise_offset_days: int | None = None
    promise_kept: bool = False
    #: What the customer MEANS by their reply. The agent must recover this from the
    #: text; it is never on any schema the agent receives.
    reply_intent: str = ""

    #: Set when the failure is an outage rather than the customer's doing.
    issuer: str = ""
    payday_aligned: bool = False
    amount_paise: Money = Money(0)
    occurred_at: datetime | None = None
