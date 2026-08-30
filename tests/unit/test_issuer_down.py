"""ISSUER_DOWN: suppress the contact, and do not consume a retry attempt.

`bank_technical_error` PLUS an active high-severity downtime for THAT instrument
means the failure is the bank's, not the customer's. Matching on the instrument
rather than on the rail is the difference between suppressing the handful of
customers whose bank is down and suppressing everyone on UPI.

No generic dunning tool has this, which is exactly why it needs a test that can fail.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from src.agent.policy.engine import active_rules, decide_to_fixed_point
from src.agent.policy.rules import issuer_down
from src.agent.policy.context import RuleContext
from src.core.enums import Arm, Decision, PaymentMethod, RecordType, RuleName
from src.core.types import DowntimeWindow
from src.harness import arms as arm_registry
from src.harness.runner import run, world_for
from tests.factories import DAY0, customer, debit_proposal, event, history, proposal


def _downtime(severity="high", *, issuer="PUNB", method=PaymentMethod.UPI_AUTOPAY,
              start=None, hours=14):
    # Spans both the 14:00 debit slot and the 20:40 tick. A window that opens AFTER
    # the action it is meant to suppress is a fixture that tests nothing.
    start = start if start is not None else DAY0.replace(hour=10)
    return DowntimeWindow(
        downtime_id="down_0429171", method=method, severity=severity, status="started",
        instrument={"psp": issuer, "flow": method.value},
        started_at=start, resolved_at=start + timedelta(hours=hours))


def _ctx(p, h):
    ev = event(error_reason="bank_technical_error", error_source="issuer_bank",
               instrument={"psp": "PUNB", "flow": "upi_autopay"})
    return RuleContext(p, ev, customer(), h, DAY0, active_rules())


def test_it_suppresses_a_contact_during_a_high_severity_outage():
    out = issuer_down(_ctx(proposal(), history(downtimes=(_downtime(),))))
    assert out is not None and out.decision is Decision.DENY
    assert "the bank is down, not the customer" in out.detail
    assert "psp=PUNB" in out.detail


def test_it_suppresses_a_debit_too_so_no_attempt_is_consumed():
    """"do NOT consume a retry attempt" is structurally true rather than promised: a
    denied action never reaches the executor, so it never reaches the world's
    attempt counter."""
    out = issuer_down(_ctx(debit_proposal(), history(downtimes=(_downtime(),))))
    assert out is not None and out.decision is Decision.DENY


def test_the_attempt_counter_does_not_advance_when_a_debit_is_suppressed():
    from src.agent.exec.executor import Executor
    from src.audit.sink import MemorySink
    from src.core.types import ActionResult, RunId

    class Port:
        def __init__(self):
            self.calls = 0

        def perform(self, action):
            self.calls += 1
            return ActionResult(delivered=True)

    ev = event(error_reason="bank_technical_error", error_source="issuer_bank",
               instrument={"psp": "PUNB", "flow": "upi_autopay"})
    h = history(downtimes=(_downtime(),),
                last_pre_debit_notice_at=DAY0 - timedelta(hours=48))
    from src.agent.policy.engine import PolicyGate
    v = PolicyGate().evaluate(debit_proposal(scheduled_at=DAY0.replace(hour=14)),
                              ev, customer(), h, DAY0)
    assert v.decision is Decision.DENY and v.strictest is RuleName.ISSUER_DOWN

    port = Port()
    Executor(sink=MemorySink(), port=port, run_id=RunId("run_t"),
             arm=Arm.C).execute(v, now=DAY0)
    assert port.calls == 0, "the world was touched, so an attempt was consumed"


def test_it_does_not_fire_for_a_low_or_medium_severity_downtime():
    """Only `severities_that_suppress` from config. Suppressing on every downtime
    would silence the whole book on a minor degradation."""
    for sev in ("medium", "low"):
        assert issuer_down(_ctx(proposal(), history(downtimes=(_downtime(sev),)))) is None


def test_it_does_not_fire_for_a_different_instrument():
    """THE test that matters. If this passes only because the rails match, the rule
    is suppressing everyone on UPI rather than the customers whose bank is down."""
    assert issuer_down(_ctx(proposal(),
                            history(downtimes=(_downtime(issuer="HDFC"),)))) is None


def test_it_does_not_fire_for_a_different_rail():
    assert issuer_down(_ctx(proposal(),
                            history(downtimes=(_downtime(method=PaymentMethod.EMANDATE),)))) \
        is None


def test_it_re_arms_once_the_downtime_resolves():
    """`payment.downtime.resolved` closes the window and the rule stops firing, with
    no state to reset -- the window is data, not a flag."""
    old = _downtime(start=DAY0 - timedelta(hours=48), hours=6)
    assert issuer_down(_ctx(proposal(), history(downtimes=(old,)))) is None


def test_it_does_not_fire_when_the_failure_is_not_a_bank_technical_error():
    """An insufficient-funds failure during a bank outage is still the customer's
    balance. Suppressing it would lose a recoverable case and call it compassion."""
    ev = event(error_reason="insufficient_funds",
               instrument={"psp": "PUNB", "flow": "upi_autopay"})
    ctx = RuleContext(proposal(), ev, customer(), history(downtimes=(_downtime(),)),
                      DAY0, active_rules())
    assert issuer_down(ctx) is None


def test_the_run_reports_suppressed_contacts_as_a_first_class_number():
    """"contacts we did not send because the bank was down, not the customer" is a
    headline, so it has to be derivable from the log."""
    spec = world_for(7)
    result = run(Arm.C, arm_registry.build(Arm.C), 7, spec=spec,
                 gate=arm_registry.gate_for(Arm.C))
    suppressed = [r for r in result.records
                  if r.record_type is RecordType.REFUSAL
                  and r.payload.get("rule") == RuleName.ISSUER_DOWN.value]
    assert result.metrics.pooled.suppressed_by_issuer_down == len(suppressed)
    assert result.metrics.pooled.suppressed_by_issuer_down > 0, (
        "the rule never fired in a whole run -- it is dead code wearing a passing test")
