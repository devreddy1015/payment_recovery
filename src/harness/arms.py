"""The arms. Every one implements the frozen `Decider` protocol and every one runs
through an IDENTICAL harness code path, so any difference in the reported numbers is
a difference in the DECISION, not a difference in the plumbing.

Arm B is the load-bearing definition in this project. It is not a strawman retry
loop: it is Razorpay's own documented behaviour, and that behaviour is DIFFERENT ON
EVERY RAIL. Averaging the rails would hide exactly where the system earns its place.
"""

from __future__ import annotations

import random
from datetime import datetime, time, timedelta
from typing import ClassVar, Sequence

from dataclasses import replace

from src.agent.diagnose.protocol import PassthroughDiagnoser
from src.agent.tier0.classify import classify
from src.agent.tier0.propose import propose
from src.core.config import cal, load_yaml
from src.core.enums import (
    CONTACT_ACTIONS,
    ActionType,
    Arm,
    FailureReason,
    Channel,
    ChannelSeverity,
    MessageCategory,
    PaymentMethod,
)
from src.core.types import (
    IST,
    ActionProposal,
    Customer,
    EventHistory,
    Money,
    RevenueAtRiskEvent,
)

PROPOSER_B = "razorpay.native.v1"


class ArmA:
    """Returns [] always. Organic recovery. The counterfactual, and the reason any
    number in this repo means anything."""

    arm: ClassVar[Arm] = Arm.A
    label = "A  no intervention (control)"

    def decide(self, event, customer, history, now, rng) -> list[ActionProposal]:
        return []


class ArmB:
    """Razorpay's DOCUMENTED native behaviour, per rail.

    card_subscription -- 4 attempts at T+0/T+1/T+2/T+3, `subscription.pending`
        between attempts and `halted` after; templated English email AND SMS at
        Charge Failed and at Halted, with an Update Card link.
    emandate -- holiday-shifted (charge at T-1 if T is a holiday, T-3 if both T and
        T-1 are), and the next retry only fires once the previous outcome is known.
        The retry COUNT is a business default and is labelled as one: Razorpay
        publishes the shift rule and the gating rule but no count.
    upi_autopay WITH the notification object on the order -- ZERO platform retries.
        Verbatim: "We will not attempt any retry if the debit fails for tokens with
        the notification object in the created order." Only lifecycle notifications.
    payment_link -- reminders capped at 3, sent only 11:00-12:00 and 15:00-17:00.
    """

    arm: ClassVar[Arm] = Arm.B
    label = "B  Razorpay default (per rail)"

    def __init__(self) -> None:
        sim = load_yaml("simulator.yaml")
        self._holidays = frozenset(sim["holidays"])
        self._card_offsets = list(cal("platform_behaviour.card_subscription_retry_offsets_days"))
        self._max_auth = int(cal("platform_behaviour.card_subscription_max_auth_attempts"))
        self._emandate_offsets = list(
            cal("platform_behaviour_business_defaults.emandate_retry_offsets_days"))
        self._link_offsets = list(
            cal("platform_behaviour_business_defaults.payment_link_reminder_offsets_days"))
        self._link_max = int(cal("platform_behaviour.payment_link_max_reminders"))
        self._link_windows = list(cal("platform_behaviour.payment_link_reminder_windows"))

    # -- helpers -------------------------------------------------------------- #

    @staticmethod
    def _days_since(event: RevenueAtRiskEvent, now: datetime) -> int:
        return (now.date() - event.occurred_at.date()).days

    def _is_holiday(self, d: datetime) -> bool:
        return d.date().isoformat() in self._holidays

    def _holiday_shift(self, target: datetime) -> datetime:
        """Charge at T-1 if T is a holiday, T-3 if both T and T-1 are.

        The shift moves the charge EARLIER, which is the documented behaviour: the
        bank does not process on a holiday, so the debit is pulled forward rather
        than pushed back.
        """
        if not self._is_holiday(target):
            return target
        if self._is_holiday(target - timedelta(days=1)):
            return target - timedelta(days=3)
        return target - timedelta(days=1)

    @staticmethod
    def _msg(event, customer, at: datetime, channel: Channel, idx: int,
             rationale: str) -> ActionProposal:
        return ActionProposal(
            event_id=event.event_id, customer_id=event.customer_id,
            action_type=ActionType.SEND_MESSAGE, scheduled_at=at,
            amount_paise=event.amount_paise, channel=channel,
            # EMAIL has no rung of its own on the intrusiveness ladder; it sits at the
            # SMS rung, which `allow_repeat_rung` permits. See docs/DECISIONS.md.
            severity_rung=ChannelSeverity.SMS if channel in (Channel.SMS, Channel.EMAIL)
            else ChannelSeverity.WHATSAPP,
            purpose=MessageCategory.SERVICE_INFERRED, attempt_index=idx,
            method=event.method, proposer=PROPOSER_B, rationale=rationale,
        )

    @staticmethod
    def _debit(event, at: datetime, idx: int, rationale: str) -> ActionProposal:
        return ActionProposal(
            event_id=event.event_id, customer_id=event.customer_id,
            action_type=ActionType.RETRY_DEBIT, scheduled_at=at,
            amount_paise=event.amount_paise, channel=Channel.NONE,
            severity_rung=ChannelSeverity.SILENT_RETRY,
            purpose=MessageCategory.TRANSACTIONAL, attempt_index=idx,
            method=event.method, proposer=PROPOSER_B, rationale=rationale,
        )

    # -- the one entry point --------------------------------------------------- #

    def decide(self, event, customer: Customer, history: EventHistory,
               now: datetime, rng: random.Random) -> list[ActionProposal]:
        d = self._days_since(event, now)
        if event.method is PaymentMethod.CARD_SUBSCRIPTION:
            return self._card(event, customer, history, now, d)
        if event.method is PaymentMethod.EMANDATE:
            return self._emandate(event, customer, history, now, d)
        if event.method is PaymentMethod.UPI_AUTOPAY:
            return self._upi(event, customer, history, now, d)
        return self._link(event, customer, history, now, d)

    # -- per rail -------------------------------------------------------------- #

    def _card(self, event, customer, history, now, d) -> list[ActionProposal]:
        out: list[ActionProposal] = []
        # Charge Failed: templated English email AND SMS, with an Update Card link.
        #
        # attempt_index is part of the idempotency key and channel is NOT, so the
        # email and the SMS must carry DIFFERENT indices or the second one dedupes
        # against the first and the customer never gets it. They are two distinct
        # contacts, so two distinct indices is the correct model, not a workaround.
        if d == 0:
            out.append(self._msg(event, customer, now, Channel.EMAIL, 0, "Charge Failed email"))
            out.append(self._msg(event, customer, now, Channel.SMS, 1, "Charge Failed SMS"))
        # T+1 / T+2 / T+3. Offset 0 was the original charge, which already failed.
        retry_offsets = [o for o in self._card_offsets if o > 0]
        if d in retry_offsets and event.auth_attempts < self._max_auth:
            out.append(self._debit(event, now, retry_offsets.index(d) + 1,
                                   f"Razorpay card ladder T+{d}"))
        # Halted, after the last attempt.
        if d == max(retry_offsets):
            out.append(self._msg(event, customer, now, Channel.EMAIL, 2, "Halted email"))
            out.append(self._msg(event, customer, now, Channel.SMS, 3, "Halted SMS"))
        return out

    def _emandate(self, event, customer, history, now, d) -> list[ActionProposal]:
        out: list[ActionProposal] = []
        if d == 0:
            out.append(self._msg(event, customer, now, Channel.EMAIL, 0,
                                 "eMandate debit failed notification"))
        for i, offset in enumerate(self._emandate_offsets):
            target = self._holiday_shift(event.occurred_at + timedelta(days=offset))
            if target.date() != now.date():
                continue
            # "the next retry only fires once the previous payment's outcome is known"
            if history.attempts_for_event(event.event_id) > i:
                continue
            out.append(self._debit(
                event, now.replace(tzinfo=IST), i + 1,
                f"eMandate retry T+{offset}"
                + (" (holiday-shifted)" if target.date()
                   != (event.occurred_at + timedelta(days=offset)).date() else "")))
        return out

    def _upi(self, event, customer, history, now, d) -> list[ActionProposal]:
        """ZERO platform retries when the notification object is present on the order.

        This is the hero rail and it is where the incumbent does nothing at all. It
        is also 45% of the book, which is why the pooled number and the per-rail
        number tell different stories.
        """
        if d != 0:
            return []
        out = [self._msg(event, customer, now, Channel.SMS, 0,
                         "UPI AutoPay lifecycle notification")]
        if not event.notification_object_present:
            # No notification object: Razorpay's normal subsequent-payment retry applies.
            out.append(self._debit(event, now, 1, "UPI retry (no notification object)"))
        return out

    def _link(self, event, customer, history, now, d) -> list[ActionProposal]:
        """Reminders capped at 3, sent only 11:00-12:00 and 15:00-17:00."""
        sent = len(history.contacts_for_event(event.event_id))
        if d not in self._link_offsets or sent >= self._link_max:
            return []
        start_s, _end_s = self._link_windows[0]
        h, m = (int(x) for x in start_s.split(":"))
        # SAME day, inside the documented 11:00-12:00 window. The tick is one
        # decision instant for the whole day; placing the reminder at 11:00 on the
        # day it was decided is what Razorpay's cadence actually does. Pushing it to
        # tomorrow meant it was executed a day early against tomorrow's timestamp,
        # which the deferral rule now refuses outright.
        at = now.replace(hour=h, minute=m, second=0, microsecond=0)
        return [self._msg(event, customer, at, Channel.SMS, sent,
                          f"Payment Link reminder {sent + 1}/{self._link_max}")]


class ArmC:
    """The system. Tier-0 classify -> bounded proposal -> the real policy gate.

    Note what is NOT here: the gate. `decide` proposes; it has no authority. The
    harness holds the gate and the executor, and swapping the gate is the only
    difference between this arm and Arm D.
    """

    arm: ClassVar[Arm] = Arm.C
    label = "C  Control Arm"

    def __init__(self) -> None:
        self._diagnoser = PassthroughDiagnoser()

    def decide(self, event, customer: Customer, history: EventHistory,
               now: datetime, rng: random.Random) -> list[ActionProposal]:
        classification = classify(event)
        diagnosis = self._diagnoser.diagnose(event, classification)
        if diagnosis.escalate:
            # Module 7 is a documented STUB. Escalating what the vendor itself
            # documents as unknowable beats a model guessing, and the rupee value in
            # this bucket is reported rather than hidden. See docs/DECISIONS.md D1.
            classification = replace(classification, reason=FailureReason.AMBIGUOUS)
        return propose(classification, event, customer, history, now)


class ArmBPrime(ArmB):
    """Razorpay's fixed cadence, spending Arm C's REALISED per-customer contact budget.

    This arm exists to answer one reframing, and it is the reframing a good reviewer
    reaches for first: *"your lift is not diagnostic intelligence, it is just more
    messages."* Without B-prime the misspecification sweep can be read as evidence of
    a trivial result -- and on this world the reframing would actually point the
    other way, because Arm C sends FEWER messages than Arm B, not more.

    So B-prime is the incumbent's cadence held to the challenger's volume. Any
    remaining difference is decision quality: which action, on which rail, at which
    hour, to which customer.

    The budget is per customer and is the count Arm C ACTUALLY executed at this seed,
    not the cap it was allowed. Using the cap would hand B-prime a budget Arm C never
    spent.
    """

    arm: ClassVar[Arm] = Arm.B_PRIME
    label = "B' volume-matched"

    def __init__(self, budget: "dict[str, int] | None" = None) -> None:
        super().__init__()
        self._budget = dict(budget or {})

    def decide(self, event, customer, history, now, rng) -> list[ActionProposal]:
        proposals = super().decide(event, customer, history, now, rng)
        allowed = self._budget.get(str(event.customer_id), 0)
        spent = len(history.contacts)
        out: list[ActionProposal] = []
        for p in proposals:
            if p.action_type in CONTACT_ACTIONS:
                if spent >= allowed:
                    continue
                spent += 1
            out.append(p)
        return out


class ArmD(ArmC):
    """Arm C with the gate removed. The DECIDER is unchanged -- this class adds no
    behaviour and `tests/unit/test_arm_d.py` asserts that by identity, not by
    inspection. The difference lives entirely in which Gate the harness holds."""

    arm: ClassVar[Arm] = Arm.D
    label = "D  gate removed"


def build(arm: Arm):
    if arm is Arm.A:
        return ArmA()
    if arm is Arm.B:
        return ArmB()
    if arm is Arm.C:
        return ArmC()
    if arm is Arm.D:
        return ArmD()
    if arm is Arm.B_PRIME:
        # Built without a budget here; the harness supplies one via `build_b_prime`
        # after running Arm C at the same seed. A B-prime with an empty budget sends
        # nothing, which is a loud failure rather than a quiet one.
        return ArmBPrime()
    raise NotImplementedError(f"arm {arm.value} is not built yet")


def realised_contact_budget(records) -> dict[str, int]:
    """Per-customer contacts Arm C ACTUALLY executed. Read off the log, not off config."""
    from src.core.enums import RecordType
    out: dict[str, int] = {}
    for rec in records:
        if rec.record_type is RecordType.EXECUTION and rec.payload.get("is_contact"):
            out[str(rec.customer_id)] = out.get(str(rec.customer_id), 0) + 1
    return out


def gate_for(arm: Arm):
    """Which gate each arm runs behind. A and B are BASELINES, not gated agents --
    the arm table's policy column says n/a for both, and modelling them any other way
    would make the incumbent look compliant because we made it so."""
    from src.agent.policy.base import NullPolicy
    from src.agent.policy.counting import CountingNullPolicy
    from src.agent.policy.engine import PolicyGate

    if arm is Arm.C:
        return PolicyGate()
    if arm is Arm.D:
        return CountingNullPolicy()
    return NullPolicy()
