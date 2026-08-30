"""Frozen dataclasses. Zero internal dependencies beyond src.core.enums.

MONEY IS ALWAYS int PAISE. Never float, never rupees. A float rupee amount is a
correctness bug in a payments system and this repo will not represent one.

DATETIMES ARE ALWAYS tz-aware Asia/Kolkata. `date` is banned in any position where
a time-of-day question can be asked: quiet hours are a question about a time of
day and a date cannot answer it.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, ClassVar, Mapping, NewType
from zoneinfo import ZoneInfo

from src.core.enums import (
    ActionType,
    Arm,
    Binds,
    Channel,
    ChannelSeverity,
    Confidence,
    ConsentBasis,
    ContractStatus,
    Decision,
    ErrorReason,
    ErrorSource,
    ErrorStep,
    FailureReason,
    Intent,
    MandateState,
    MessageCategory,
    Outcome,
    PaymentMethod,
    PreferenceStatus,
    RecordType,
    RuleBasis,
    RuleName,
    Surface,
)

IST = ZoneInfo("Asia/Kolkata")

Money = NewType("Money", int)          # PAISE. Always. No exceptions.
CustomerId = NewType("CustomerId", str)
EventId = NewType("EventId", str)
RunId = NewType("RunId", str)


def rupees(paise: Money | int) -> str:
    """Render paise as an Indian-grouped rupee string. Display only, never math."""
    n, neg = abs(int(paise)), int(paise) < 0
    whole, frac = divmod(n, 100)
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return f"{'-' if neg else ''}Rs {s}.{frac:02d}"


def rupees_short(paise: Money | int) -> str:
    """As `rupees`, but drops a zero paise fraction. Display only.

    The 80-column demo frame is protected geometry: three characters of ".00" on
    a whole-rupee amount is the difference between fitting and not fitting.
    """
    s = rupees(paise)
    return s[:-3] if s.endswith(".00") else s


def ensure_ist(dt: datetime) -> datetime:
    """Reject naive datetimes at the boundary rather than guessing a zone."""
    if dt.tzinfo is None:
        raise ValueError(f"naive datetime rejected: {dt!r}; all datetimes must be tz-aware IST")
    return dt.astimezone(IST)


# --------------------------------------------------------------------------- #
# World-facing entities
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class Customer:
    customer_id: CustomerId
    name: str
    consent_basis: ConsentBasis
    preference_status: PreferenceStatus
    contract_status: ContractStatus
    is_regulated_lender_customer: bool = False   # gates RECOVERY_AGENT_HOURS; default False
    consent_revoked_at: datetime | None = None
    dispute_open: bool = False
    locale: str = "hi-IN"


@dataclass(frozen=True, slots=True)
class DowntimeWindow:
    """payment.downtime.started/.updated/.resolved side-channel."""

    downtime_id: str
    method: PaymentMethod
    severity: str                 # high | medium | low
    status: str                   # started | updated | resolved
    instrument: Mapping[str, str] # bank / issuer / network / psp / vpa_handle / card_type / flow
    started_at: datetime
    resolved_at: datetime | None = None

    def covers(self, at: datetime) -> bool:
        if at < self.started_at:
            return False
        return self.resolved_at is None or at < self.resolved_at


@dataclass(frozen=True, slots=True)
class RevenueAtRiskEvent:
    """Base of the discriminated union. Discriminant is `.surface`.

    This is the ONLY view the agent gets. No ground-truth field may appear here
    -- tests/arch/test_i9_sim_firewall.py asserts that by name.
    """

    event_id: EventId
    surface: Surface
    customer_id: CustomerId
    occurred_at: datetime
    amount_paise: Money
    method: PaymentMethod


@dataclass(frozen=True, slots=True)
class FailureEvent(RevenueAtRiskEvent):
    """Mirrors Razorpay's real `payment.failed` envelope.

    Razorpay FLATTENS the error fields onto the payment entity as
    error_code / error_description / error_source / error_step / error_reason
    rather than nesting them under `error`. Getting this wrong is exactly what an
    invented schema gets wrong, so we get it right.
    """

    payment_id: str = ""
    order_id: str = ""
    subscription_id: str | None = None
    invoice_id: str | None = None
    error_code: str = ""                     # BAD_REQUEST_ERROR | GATEWAY_ERROR
    error_description: str = ""
    error_source: str = ErrorSource.UNKNOWN.value   # str, NOT the enum: tolerate out-of-enum
    error_step: str = ErrorStep.UNKNOWN.value
    error_reason: str = ErrorReason.PAYMENT_FAILED.value
    auth_attempts: int = 0                   # vendor-supplied counter, read off the entity
    charge_at: datetime | None = None
    mandate_state: MandateState = MandateState.NONE
    notification_object_present: bool = False  # UPI AutoPay: True => Razorpay does NOT retry
    pre_debit_notice_sent_at: datetime | None = None
    merchant_name: str = ""
    #: bank / issuer / network / psp (incl. bhim) / vpa_handle / card_type / flow.
    #: The SAME key space as DowntimeWindow.instrument, which is what lets
    #: ISSUER_DOWN correlate a failure with an outage at per-instrument granularity.
    instrument: Mapping[str, str] = field(default_factory=dict)

    @property
    def reason_enum(self) -> ErrorReason | None:
        """None when Razorpay sends a value outside our closed enum. Tolerated by design."""
        try:
            return ErrorReason(self.error_reason)
        except ValueError:
            return None


# --------------------------------------------------------------------------- #
# Agent output
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class ActionProposal:
    """What the decision layer WANTS to do. It has no authority to do it."""

    event_id: EventId
    customer_id: CustomerId
    action_type: ActionType
    scheduled_at: datetime            # a datetime, NOT a date
    amount_paise: Money
    channel: Channel
    severity_rung: ChannelSeverity
    purpose: MessageCategory
    attempt_index: int
    method: PaymentMethod
    proposer: str                     # e.g. "tier0.v3" -- printed in the audit trail
    slots: Mapping[str, str] = field(default_factory=dict)
    body: str | None = None           # filled by M8A only; None until then
    rationale: str = ""

    def with_(self, **kw: Any) -> "ActionProposal":
        """A MODIFY produces a COMPLETE replacement, never a patch."""
        return replace(self, **kw)


@dataclass(frozen=True, slots=True)
class FiredRule:
    rule: RuleName
    decision: Decision
    severity: int
    basis: RuleBasis
    citation: str
    binds: Binds
    detail: str
    confidence: Confidence | None = None
    effective_date: str = ""

    @property
    def effective_pretty(self) -> str:
        """`2026-04-21` -> `21 Apr 2026`. The frame reads to a human, not a parser."""
        if not self.effective_date:
            return ""
        y, m, d = self.effective_date.split("-")
        months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
                  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
        return f"{int(d)} {months[int(m) - 1]} {y}"


@dataclass(frozen=True, slots=True)
class PolicyVerdict:
    """DENY beats MODIFY beats ALLOW. `strictest` is the highest-severity rule that
    fired, with a deterministic tie-break on rule name -- never the first checked."""

    decision: Decision
    proposal: ActionProposal
    rules_evaluated: tuple[RuleName, ...]
    rules_fired: tuple[FiredRule, ...]
    strictest: RuleName | None = None
    severity: int = 0
    citation: str = ""
    basis: RuleBasis | None = None
    binds: Binds = Binds.NONE
    modified_proposal: ActionProposal | None = None
    detail: str = ""

    @property
    def effective_proposal(self) -> ActionProposal:
        """What the executor is authorised to send. I1 hashes THIS, not `.proposal`
        -- that equality is what catches the MODIFY bug where the executor sends
        the original instead of the replacement."""
        return self.modified_proposal if self.modified_proposal is not None else self.proposal

    @property
    def permits_action(self) -> bool:
        return self.decision in (Decision.ALLOW, Decision.MODIFY)


def _calling_module(skip: str) -> str:
    """The first module up the stack that is not `skip`.

    `dataclasses` compiles the generated `__init__` with THIS module's globals, so
    frame 1 inside `__post_init__` is always `src.core.types` and a naive
    `_getframe(1)` guard rejects every construction, including the legitimate one.
    Walking out of this module is the fix. See BREAKAGE.md 2026-08-30.
    """
    depth = 1
    while depth < 16:
        try:
            frame = sys._getframe(depth)
        except ValueError:
            break
        name = frame.f_globals.get("__name__", "")
        if name != skip:
            return name
        depth += 1
    return ""


def raise_if_not_executor() -> None:
    """The runtime half of I1. The static half is
    tests/arch/test_i1_executor_is_sole_actuator.py, which walks the AST of every
    module in the tree -- a grep is not a proof."""
    caller = _calling_module(__name__)
    if caller not in ExecutedAction._ALLOWED_CONSTRUCTOR:
        raise PermissionError(
            f"ExecutedAction may only be constructed inside "
            f"{ExecutedAction._ALLOWED_CONSTRUCTOR[0]}; attempted from {caller!r}. "
            "The executor is the only actuator (CLAUDE.md invariant I1)."
        )


@dataclass(frozen=True, slots=True)
class ExecutedAction:
    """Proof that something actually happened in the world.

    CONSTRUCTIBLE ONLY INSIDE src.agent.exec.executor. Enforced twice:
      * at runtime, by the caller-module guard in __post_init__ below;
      * statically, by tests/arch/test_i1_executor_is_sole_actuator.py, which walks
        the AST of every module in the tree. A grep is not a proof and a panel
        knows it.
    """

    idempotency_key: str
    event_id: EventId
    customer_id: CustomerId
    action_type: ActionType
    channel: Channel
    severity_rung: ChannelSeverity
    amount_paise: Money
    scheduled_at: datetime          # DATA on the record -- never part of the key
    executed_at: datetime
    arm: Arm
    run_id: RunId
    attempt_index: int
    verdict_decision: Decision
    proposal_hash: str
    outcome: Outcome = Outcome.PENDING
    body: str | None = None

    #: ClassVar, NOT a field. As an annotated field it would be a constructor
    #: PARAMETER, and any caller could pass its own module name and walk straight
    #: through the guard. See BREAKAGE.md 2026-08-30.
    _ALLOWED_CONSTRUCTOR: ClassVar[tuple[str, ...]] = ("src.agent.exec.executor",)

    def __post_init__(self) -> None:
        raise_if_not_executor()


@dataclass(frozen=True, slots=True)
class ActionResult:
    """What the world says came back from an action. The executor RECORDS this; it
    never invents it. Lives in core because the simulator and the executor both need
    it and core is the only package both are permitted to depend on -- putting it in
    the executor would have made `src/sim` import `src/agent`, which is the right
    direction for the linter and the wrong direction for the architecture.
    """

    delivered: bool
    recovered_at: datetime | None = None
    recovered_paise: Money | None = None
    #: The customer revoked consent in response to this contact. ABSORBING from here.
    opted_out: bool = False
    #: Free-text reply, romanised Hinglish. M8B parses it in Session 7.
    reply_text: str = ""
    detail: str = ""


@dataclass(frozen=True, slots=True)
class PromiseToPay:
    """M8B output (Session 7). Present here so the audit schema is frozen today."""

    event_id: EventId
    customer_id: CustomerId
    intent: Intent
    raw_text: str
    message_at: datetime
    promised_at: datetime | None = None
    promised_amount_paise: Money | None = None
    confidence: float = 0.0
    resolver: str = ""              # which relative-date rule resolved it


# --------------------------------------------------------------------------- #
# The only state
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class AuditRecord:
    """Append-only JSONL. ONE record per proposal, verdict, execution and outcome."""

    record_id: str
    record_type: RecordType
    logical_ts: datetime            # hashed
    wall_ts: datetime               # NEVER hashed, NEVER compared
    run_id: RunId
    arm: Arm
    event_id: EventId
    customer_id: CustomerId
    actor: str                      # "tier0.v3" | "policy.v1" | "executor.v1" | "world"
    inputs_hash: str
    payload: Mapping[str, Any] = field(default_factory=dict)
    model_name: str | None = None       # LLM-produced records only
    prompt_version: str | None = None   # LLM-produced records only
    usage: Mapping[str, int] | None = None


@dataclass(frozen=True, slots=True)
class ContactRecord:
    at: datetime
    event_id: EventId
    channel: Channel
    severity_rung: ChannelSeverity
    action_type: ActionType
    category: MessageCategory
    cost_paise: Money


@dataclass(frozen=True, slots=True)
class DebitRecord:
    at: datetime
    event_id: EventId
    amount_paise: Money
    attempt_index: int
    outcome: Outcome


@dataclass(frozen=True, slots=True)
class EventHistory:
    """Produced by exactly one pure fold, `project_history(log, cid, now)`.

    The policy engine's view of history and the replay CLI's reconstruction are
    the SAME fold, so they cannot drift. There is no parallel store.
    """

    customer_id: CustomerId
    now: datetime
    contacts: tuple[ContactRecord, ...] = ()
    debits: tuple[DebitRecord, ...] = ()
    executed_keys: frozenset[str] = frozenset()
    opt_out_at: datetime | None = None
    dispute_open: bool = False
    last_pre_debit_notice_at: datetime | None = None
    promise: PromiseToPay | None = None
    downtimes: tuple[DowntimeWindow, ...] = ()
    last_transaction_at: datetime | None = None

    # -- derived views the rules read; all pure, all computed off `now` --

    @property
    def last_contact_at(self) -> datetime | None:
        return max((c.at for c in self.contacts), default=None)

    @property
    def highest_rung(self) -> ChannelSeverity | None:
        return max((c.severity_rung for c in self.contacts), default=None)

    def contacts_within(self, window: timedelta) -> tuple[ContactRecord, ...]:
        """ROLLING window, never calendar. A calendar reset creates exactly the
        month-boundary burst the cap exists to prevent."""
        cutoff = self.now - window
        return tuple(c for c in self.contacts if c.at > cutoff)

    def spend_within(self, window: timedelta) -> Money:
        return Money(sum(int(c.cost_paise) for c in self.contacts_within(window)))

    def attempts_for_event(self, event_id: EventId) -> int:
        """OUR debit attempts on this event. Not the platform's `auth_attempts`,
        which is read off the entity and counts Razorpay's own ladder."""
        return sum(1 for d in self.debits if d.event_id == event_id)

    def contacts_for_event(self, event_id: EventId) -> tuple[ContactRecord, ...]:
        return tuple(c for c in self.contacts if c.event_id == event_id)

    def active_downtime(self, method: PaymentMethod, instrument_key: str,
                        instrument_value: str, at: datetime) -> DowntimeWindow | None:
        for d in self.downtimes:
            if d.method is method and d.covers(at) \
                    and d.instrument.get(instrument_key) == instrument_value:
                return d
        return None


@dataclass(frozen=True, slots=True)
class RuleSpec:
    """One row of config/policy.yaml, after schema validation."""

    name: RuleName
    basis: RuleBasis
    severity: int
    enabled: bool = True
    citation: str = ""
    effective_date: str = ""
    binds: Binds = Binds.NONE
    confidence: Confidence | None = None
    rationale: str = ""
    params: Mapping[str, Any] = field(default_factory=dict)


__all__ = [
    "IST", "Money", "CustomerId", "EventId", "RunId", "rupees", "rupees_short",
    "ensure_ist",
    "Customer", "DowntimeWindow", "RevenueAtRiskEvent", "FailureEvent",
    "ActionProposal", "FiredRule", "PolicyVerdict", "ExecutedAction", "ActionResult",
    "PromiseToPay",
    "AuditRecord", "ContactRecord", "DebitRecord", "EventHistory", "RuleSpec",
]
