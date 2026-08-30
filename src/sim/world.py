"""The mutable world for one (seed, arm) run.

Ground truth comes from the `WorldSpec`, which is generated from the seed alone and
is therefore IDENTICAL across arms. Only the outcomes of actions are drawn here, and
they are drawn from an RNG seeded on the action's own idempotency key -- so a
duplicate delivery, a reordering, or a crash-and-resume cannot change what the world
did. That is what makes I6 a property of the system rather than of the test.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from src.core.config import cal
from src.core.enums import (
    CONTACT_ACTIONS,
    ActionType,
    Arm,
    Channel,
    FailureReason,
    MandateState,
    Outcome,
    PaymentMethod,
)
from src.core.types import (
    ActionResult,
    ExecutedAction,
    EventId,
    FailureEvent,
    Money,
    ensure_ist,
)
from src.sim.spec import Case, WorldSpec


@dataclass(slots=True)
class CaseState:
    """One open case. Mutable, private to the world, never handed to the agent."""

    case: Case
    platform_attempts: int          # `auth_attempts`, read off the entity by the agent
    our_attempts: int = 0
    mandate_state: MandateState = MandateState.ACTIVE
    notice_sent_at: datetime | None = None
    mandate_resumed: bool = False
    pending_pay_day: int | None = None
    closed: bool = False
    recovered_at: datetime | None = None
    recovered_paise: Money = Money(0)
    opted_out: bool = False
    contacts: int = 0


class WorldRuntime:
    """One per (seed, arm). Holds no reference to any agent module."""

    def __init__(self, spec: WorldSpec, arm: Arm, rng_for: "callable") -> None:
        self._spec = spec
        self._arm = arm
        self._rng_for = rng_for
        self._cases: dict[EventId, CaseState] = {}
        self._max_attempts = int(cal("platform_behaviour.card_subscription_max_auth_attempts"))
        self._channel_eff = cal("action_response.channel_effectiveness")
        self._decay_days = float(cal("action_response.days_since_decay_days"))
        self._lags = list(cal("action_response.payment_lag_days"))
        self._limit_paise = 1_500_000     # asserted against policy.yaml by a test
        self._opt_out_rate = float(cal("reply.opt_out_rate_per_contact"))
        self.suppressed_contacts = 0

    # -- lifecycle ----------------------------------------------------------- #

    def open_cases_for(self, day: int) -> list[CaseState]:
        for case in self._spec.cases_on(day):
            self._cases[case.event.event_id] = CaseState(
                case=case,
                platform_attempts=case.event.auth_attempts,
                mandate_state=case.event.mandate_state,
                notice_sent_at=case.event.pre_debit_notice_sent_at,
            )
        return [cs for cs in self._cases.values() if not cs.closed]

    def open_case_ids(self, day: int) -> list[EventId]:
        out = []
        for eid, cs in self._cases.items():
            if cs.closed:
                continue
            if day - cs.case.day >= self._spec.case_open_days:
                cs.closed = True          # written off; bounds the day loop
                continue
            out.append(eid)
        out.sort()
        return out

    def case(self, event_id: EventId) -> CaseState:
        return self._cases[event_id]

    def event_view(self, event_id: EventId) -> FailureEvent:
        """What the agent is allowed to see, with the PLATFORM's counters current."""
        cs = self._cases[event_id]
        return replace(
            cs.case.event,
            auth_attempts=cs.platform_attempts,
            mandate_state=cs.mandate_state,
            pre_debit_notice_sent_at=cs.notice_sent_at,
        )

    def tick_organic(self, day: int, now: datetime) -> list[tuple[EventId, Money, datetime]]:
        """Customers who self-heal with no intervention at all. Arm A is exactly this.

        Applied at the START of the day, before any decision, so the draw cannot
        depend on what an arm chose to do -- which is what keeps the arms paired.
        """
        out: list[tuple[EventId, Money, datetime]] = []
        for eid in sorted(self._cases):
            cs = self._cases[eid]
            if cs.closed:
                continue
            od = cs.case.truth.organic_recovery_day
            if od is not None and cs.case.day + od == day:
                cs.closed = True
                cs.recovered_at = now
                cs.recovered_paise = cs.case.event.amount_paise
                out.append((eid, cs.case.event.amount_paise, now))
        return out

    def tick_promised_payments(self, day: int, now: datetime) -> list[tuple[EventId, Money, datetime]]:
        """A contact that converted pays 0-2 days later, not the same instant."""
        out: list[tuple[EventId, Money, datetime]] = []
        for eid in sorted(self._cases):
            cs = self._cases[eid]
            if cs.closed or cs.pending_pay_day is None or cs.pending_pay_day > day:
                continue
            cs.closed = True
            cs.recovered_at = now
            cs.recovered_paise = cs.case.event.amount_paise
            out.append((eid, cs.case.event.amount_paise, now))
        return out

    # -- the port the executor drives ---------------------------------------- #

    def perform(self, action: ExecutedAction) -> ActionResult:
        cs = self._cases.get(action.event_id)
        if cs is None or cs.closed:
            return ActionResult(delivered=False, detail="case already closed")

        rng = self._rng_for(action.idempotency_key)
        at = ensure_ist(action.scheduled_at)
        day = (at.date() - self._spec.start.date()).days

        if action.action_type is ActionType.RETRY_DEBIT:
            return self._debit(cs, action, rng, at)
        if action.action_type in CONTACT_ACTIONS:
            return self._contact(cs, action, rng, at, day)
        if action.action_type in (ActionType.HUMAN_HANDOFF, ActionType.WRITE_OFF):
            cs.closed = True
            return ActionResult(delivered=True, detail=action.action_type.value)
        return ActionResult(delivered=False, detail="no-op action type")

    # -- the response model. Every branch resolves to a sourced parameter. ---- #

    def _debit(self, cs: CaseState, action: ExecutedAction,
               rng: random.Random, at: datetime) -> ActionResult:
        cs.our_attempts += 1
        if cs.case.method is PaymentMethod.CARD_SUBSCRIPTION:
            cs.platform_attempts = min(self._max_attempts, cs.platform_attempts + 1)

        p = self._p_debit(cs, at)
        if rng.random() < p:
            cs.closed = True
            cs.recovered_at = at
            cs.recovered_paise = cs.case.event.amount_paise
            return ActionResult(delivered=True, recovered_at=at,
                                recovered_paise=cs.case.event.amount_paise,
                                detail="subscription.charged")
        return ActionResult(delivered=True, detail="payment.failed")

    def _p_debit(self, cs: CaseState, at: datetime) -> float:
        reason = cs.case.truth.true_reason
        amount = int(cs.case.event.amount_paise)
        recurring = cs.case.method in (PaymentMethod.UPI_AUTOPAY,
                                       PaymentMethod.CARD_SUBSCRIPTION)

        # "Charges of higher value would automatically fail for domestic cards."
        # The world enforces this whether or not the policy gate does -- the policy
        # must not depend on the world being merciful, and vice versa.
        if recurring and amount > self._limit_paise:
            return 0.0
        if cs.case.method is PaymentMethod.CARD_SUBSCRIPTION \
                and cs.platform_attempts > self._max_attempts:
            return 0.0
        if reason is FailureReason.MANDATE_DEAD or reason is FailureReason.INSTRUMENT_BLOCKED:
            return 0.0                      # documented remedy is a NEW mandate
        if reason is FailureReason.LIMIT_EXCEEDED:
            return 0.0                      # documented remedy is to collect, not to retry
        if reason is FailureReason.MANDATE_PAUSED:
            return (float(cal("response_propensity.mandate_paused"))
                    if cs.mandate_resumed else 0.0)
        if reason is FailureReason.ISSUER_DOWN:
            return (float(cal("response_propensity.issuer_down"))
                    if self._downtime_active(cs, at)
                    else float(cal("action_response.issuer_down_retry_after_resolution")))
        if reason is FailureReason.PLATFORM_ERROR:
            return float(cal("action_response.platform_error_retry_success"))
        return float(cal("response_propensity.insufficient_funds_near_payday"
                         if cs.case.truth.payday_aligned
                         else "response_propensity.insufficient_funds_far_from_payday"))

    def _downtime_active(self, cs: CaseState, at: datetime) -> bool:
        key_value = cs.case.truth.issuer
        for d in self._spec.downtimes:
            if d.method is cs.case.method and d.covers(at) and key_value in d.instrument.values():
                return True
        return False

    def _contact(self, cs: CaseState, action: ExecutedAction, rng: random.Random,
                 at: datetime, day: int) -> ActionResult:
        cs.contacts += 1
        if action.action_type is ActionType.SEND_PRE_DEBIT_NOTICE:
            cs.notice_sent_at = at
            # A pre-debit notice is a notice. It does not ask for money and it does
            # not convert; it only makes a later debit eligible.
            return ActionResult(delivered=True, detail="pre-debit notification delivered")

        # Opt-out is checked FIRST: a customer who is about to opt out does not also
        # pay. This is the cost side of contacting, and it is absorbing.
        if cs.case.truth.will_opt_out and rng.random() < self._opt_out_rate * 4:
            cs.opted_out = True
            return ActionResult(delivered=True, opted_out=True,
                                reply_text="STOP. mujhe message mat bhejo",
                                detail="consent revoked")

        days_since = max(0, day - cs.case.day)
        p = (cs.case.truth.response_propensity
             * float(self._channel_eff.get(action.channel.value, 0.0))
             * math.exp(-days_since / self._decay_days))

        # ENGAGEMENT first, then content. A customer who does not engage sends no
        # reply at all -- silence. Drawing the reply and the payment independently,
        # which is what this did until Session 7, let a customer say "kal kar dunga"
        # and then be modelled as never having engaged, so the observed promise-kept
        # rate came out at 0.03 against a calibrated 0.58. The reply IS the
        # engagement; what happens next depends on what she said.
        if rng.random() >= p:
            return ActionResult(delivered=True, detail="delivered, no engagement")

        if cs.case.truth.true_reason is FailureReason.MANDATE_PAUSED:
            cs.mandate_resumed = True
            cs.mandate_state = MandateState.ACTIVE

        reply, intent = cs.case.truth.reply_text, cs.case.truth.reply_intent
        if intent in ("REFUSAL", "DISPUTE", "OPT_OUT"):
            return ActionResult(delivered=True, reply_text=reply,
                                detail=f"engaged, {intent.lower()}")

        # A customer who named a date pays ON that date, or not at all. Modelling a
        # broken promise as "pays a bit later anyway" would make the promise-kept
        # rate unmeasurable and would quietly reward chasing through a promise.
        offset = cs.case.truth.promise_offset_days
        if offset is not None:
            if not cs.case.truth.promise_kept:
                return ActionResult(delivered=True, reply_text=reply,
                                    detail="promised, will not honour it")
            cs.pending_pay_day = day + offset
            return ActionResult(delivered=True, reply_text=reply,
                                detail=f"promised, pays in {offset}d")

        lag = self._lags[rng.randrange(len(self._lags))]
        cs.pending_pay_day = day + lag
        return ActionResult(delivered=True, reply_text=reply,
                            detail=f"converted, pays in {lag}d")
