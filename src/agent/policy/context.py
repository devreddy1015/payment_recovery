"""The evaluation context and the small time algebra the window rules share.

Pure. No I/O, no LLM, no clock read, no randomness -- `now` is injected and every
window question is asked of `proposal.scheduled_at`, because quiet hours constrain
when a message is SENT, not when a decision is taken.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Mapping, Sequence

from src.core.enums import ActionType, ChannelSeverity, RuleName
from src.core.types import (
    IST,
    ActionProposal,
    Customer,
    EventHistory,
    FailureEvent,
    RuleSpec,
)

#: Actions gated by the intrusiveness ladder. A RETRY_DEBIT is rung 0 and is not a
#: contact, so the ladder must not gate it -- forbidding a silent retry because a
#: WhatsApp went out yesterday would be an escalation rule that prevents de-escalation.
LADDER_ACTIONS = frozenset({
    ActionType.SEND_PRE_DEBIT_NOTICE, ActionType.SEND_MESSAGE,
    ActionType.SEND_PAYMENT_LINK, ActionType.SEND_REAUTH_LINK,
    ActionType.HUMAN_HANDOFF,
})


def parse_hhmm(s: str) -> time:
    """`"24:00"` is not a valid `time`; it is the exclusive end of the day."""
    h, m = (int(x) for x in s.split(":"))
    return time(23, 59, 59, 999999) if h >= 24 else time(h, m)


def within(at: datetime, start: str, end: str) -> bool:
    """Half-open [start, end). 10:00 is INSIDE 10:00-21:00; 21:00 is not.

    Half-open is not a detail. TCCCPR band (ix) is 21:00-24:00 and is default OFF, so
    a message at exactly 21:00 is in the blocked band, and a closed interval here
    would quietly permit it.
    """
    t = at.timetz().replace(tzinfo=None)
    return parse_hhmm(start) <= t < parse_hhmm(end)


def next_instant_in(at: datetime, windows: Sequence[Sequence[str]]) -> datetime:
    """The earliest instant at or after `at` inside one of `windows`, preserving the
    minute where possible so a rescheduled action stays recognisable in the log."""
    for day_offset in (0, 1):
        base = at + timedelta(days=day_offset)
        for start, end in windows:
            s, e = parse_hhmm(start), parse_hhmm(end)
            candidate = base.replace(hour=s.hour, minute=s.minute, second=0, microsecond=0)
            if day_offset == 0 and s <= at.timetz().replace(tzinfo=None) < e:
                return at
            if candidate >= at:
                return candidate
    return at + timedelta(days=1)


@dataclass(frozen=True, slots=True)
class RuleContext:
    """Everything a predicate may read, and nothing else."""

    proposal: ActionProposal
    event: FailureEvent
    customer: Customer
    history: EventHistory
    now: datetime
    specs: Mapping[RuleName, RuleSpec]

    def spec(self, name: RuleName) -> RuleSpec:
        return self.specs[name]

    def params(self, name: RuleName) -> Mapping:
        return self.specs[name].params

    @property
    def at(self) -> datetime:
        """The instant the action would reach the customer."""
        return self.proposal.scheduled_at

    @property
    def is_contact(self) -> bool:
        """A MESSAGE. Use this only where the rule is genuinely about message content."""
        from src.core.enums import CONTACT_ACTIONS
        return self.proposal.action_type in CONTACT_ACTIONS

    @property
    def is_outreach(self) -> bool:
        """Anything that reaches the customer, INCLUDING `HUMAN_HANDOFF`.

        This is the predicate the consent, time-window, budget, cooldown and ladder
        rules gate on. `CONTACT_ACTIONS` deliberately excludes `HUMAN_HANDOFF`
        because a handoff is not a message -- and every rule that used
        `is_contact` therefore had a hole exactly the shape of a human collections
        agent phoning a customer who had opted out. `src/eval/verify.py`, which reads
        the log instead of asking the gate, is what found it. See BREAKAGE.md.
        """
        return self.proposal.action_type in LADDER_ACTIONS

    @property
    def is_money(self) -> bool:
        from src.core.enums import MONEY_ACTIONS
        return self.proposal.action_type in MONEY_ACTIONS

    @property
    def notice_at(self) -> datetime | None:
        """The most recent pre-debit notification, from EITHER our own executed
        actions or one the platform sent outside this system."""
        ours = self.history.last_pre_debit_notice_at
        theirs = self.event.pre_debit_notice_sent_at
        if ours and theirs:
            return max(ours, theirs)
        return ours or theirs

    def with_proposal(self, proposal: ActionProposal) -> "RuleContext":
        return RuleContext(proposal, self.event, self.customer, self.history,
                           self.now, self.specs)


@dataclass(frozen=True, slots=True)
class RuleOutcome:
    """What a predicate returns when it fires. `None` means it did not."""

    decision: "object"                       # Decision; typed loosely to avoid a cycle
    detail: str
    modified: ActionProposal | None = None
