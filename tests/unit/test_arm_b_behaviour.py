"""Arm B is the load-bearing definition in this project, so it gets its own file.

It is not a strawman retry loop. It is Razorpay's DOCUMENTED behaviour, and that
behaviour is different on every rail. If any of these tests is wrong, the headline
number is comparing against a fiction.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src.core.config import cal
from src.core.enums import ActionType, Arm, Channel, PaymentMethod, RecordType
from src.core.types import IST
from src.harness import arms as arm_registry
from src.harness.arms import ArmB
from src.harness.runner import run, world_for


def _executions(records, method, action_type=None):
    return [r for r in records
            if r.record_type is RecordType.EXECUTION
            and r.payload["method"] == method.value
            and (action_type is None or r.payload["action_type"] == action_type.value)]


@pytest.fixture(scope="module")
def arm_b_run():
    return run(Arm.B, arm_registry.build(Arm.B), 7, spec=world_for(7))


def test_upi_autopay_with_a_notification_object_is_never_retried(arm_b_run):
    """Verbatim: "We will not attempt any retry if the debit fails for tokens with
    the notification object in the created order." This is 45% of the book and the
    place where the incumbent does nothing at all."""
    spec = world_for(7)
    assert all(c.event.notification_object_present for c in spec.cases
               if c.event.method is PaymentMethod.UPI_AUTOPAY)
    debits = _executions(arm_b_run.records, PaymentMethod.UPI_AUTOPAY, ActionType.RETRY_DEBIT)
    assert debits == [], f"Arm B retried a UPI AutoPay debit {len(debits)} times"


def test_upi_autopay_still_sends_the_lifecycle_notification(arm_b_run):
    """Zero retries is not zero behaviour. Razorpay still notifies, and counting that
    as "the incumbent does nothing" would overstate the lift."""
    msgs = _executions(arm_b_run.records, PaymentMethod.UPI_AUTOPAY, ActionType.SEND_MESSAGE)
    assert len(msgs) > 100


def test_card_subscription_never_exceeds_four_platform_attempts(arm_b_run):
    """auth_attempts is 1 on the first subscription.pending and 4 on halted. The
    ladder is T+0/T+1/T+2/T+3 and offset 0 is the original charge, so Arm B issues at
    most THREE retries."""
    max_auth = int(cal("platform_behaviour.card_subscription_max_auth_attempts"))
    per_event: dict[str, int] = {}
    for r in _executions(arm_b_run.records, PaymentMethod.CARD_SUBSCRIPTION,
                         ActionType.RETRY_DEBIT):
        per_event[r.event_id] = per_event.get(r.event_id, 0) + 1
    assert per_event, "the card ladder must actually fire"
    assert max(per_event.values()) <= max_auth - 1, (
        f"Arm B issued {max(per_event.values())} retries; the platform ladder allows "
        f"{max_auth - 1} on top of the original charge")


def test_card_subscription_sends_email_and_sms_at_charge_failed_and_at_halted(arm_b_run):
    """Both channels, both moments. The SMS silently deduping against the email was a
    real bug -- attempt_index is in the idempotency key and channel is not."""
    msgs = _executions(arm_b_run.records, PaymentMethod.CARD_SUBSCRIPTION,
                       ActionType.SEND_MESSAGE)
    by_event: dict[str, set[str]] = {}
    for r in msgs:
        by_event.setdefault(r.event_id, set()).add(r.payload["channel"])
    both = [e for e, ch in by_event.items() if ch >= {Channel.EMAIL.value, Channel.SMS.value}]
    assert both, "Charge Failed must go out on email AND SMS"


def test_payment_link_reminders_are_capped_at_three(arm_b_run):
    cap = int(cal("platform_behaviour.payment_link_max_reminders"))
    per_event: dict[str, int] = {}
    for r in _executions(arm_b_run.records, PaymentMethod.PAYMENT_LINK):
        per_event[r.event_id] = per_event.get(r.event_id, 0) + 1
    assert per_event and max(per_event.values()) <= cap


def test_payment_link_reminders_only_go_out_inside_the_documented_windows(arm_b_run):
    """"sent only between 11AM-12PM and 3PM-5PM". A reminder outside those is not
    Razorpay's behaviour and would inflate Arm B."""
    windows = [(tuple(int(x) for x in a.split(":")), tuple(int(x) for x in b.split(":")))
               for a, b in cal("platform_behaviour.payment_link_reminder_windows")]
    for r in _executions(arm_b_run.records, PaymentMethod.PAYMENT_LINK):
        at = datetime.fromisoformat(r.payload["scheduled_at"])
        assert any(s <= (at.hour, at.minute) < e for s, e in windows), \
            f"reminder at {at:%H:%M} is outside {windows}"


def test_emandate_holiday_shift_pulls_the_charge_earlier():
    """"charge T-1 if T is a holiday, T-3 if both T and T-1 are." The shift moves the
    charge EARLIER, because the bank does not process on a holiday."""
    b = ArmB()
    holiday = datetime(2026, 9, 13, 20, 40, tzinfo=IST)      # in simulator.yaml
    double = datetime(2026, 9, 14, 20, 40, tzinfo=IST)       # 14th and 13th both holidays
    workday = datetime(2026, 9, 8, 20, 40, tzinfo=IST)
    assert b._holiday_shift(workday) == workday
    assert b._holiday_shift(holiday) == holiday - timedelta(days=1)
    assert b._holiday_shift(double) == double - timedelta(days=3)


def test_emandate_retry_is_gated_on_the_previous_outcome(arm_b_run):
    """"the next retry only fires once the previous payment's outcome is known" --
    so no two eMandate debits for the same event on the same day."""
    seen: dict[tuple[str, str], int] = {}
    for r in _executions(arm_b_run.records, PaymentMethod.EMANDATE, ActionType.RETRY_DEBIT):
        day = datetime.fromisoformat(r.payload["scheduled_at"]).date().isoformat()
        seen[(r.event_id, day)] = seen.get((r.event_id, day), 0) + 1
    assert not [k for k, v in seen.items() if v > 1]


def test_arm_b_recovers_substantially_more_than_arm_a(arm_b_run):
    """The incumbent has to be strong or the comparison is worthless. If this ever
    inverts, Arm B has been broken, not beaten."""
    a = run(Arm.A, arm_registry.build(Arm.A), 7, spec=world_for(7))
    assert arm_b_run.metrics.pooled.recovered_paise > \
        a.metrics.pooled.recovered_paise * 2
