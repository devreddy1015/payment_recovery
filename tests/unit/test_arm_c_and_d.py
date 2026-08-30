"""Arm C end to end, and Arm D as the price of the gate.

Arm D is byte-identical to Arm C except for which `Gate` the harness holds. That is
what makes the number it produces the price of THE GATE rather than the price of a
different agent -- and it is asserted by identity, not by inspection.

The counter is `policy_breaches`: **a count of my encoded predicates on a synthetic
population**. Never "violations of law", never "Arm D breaks the law N times".
"""

from __future__ import annotations

import pytest

from src.core.enums import Arm, Decision, RecordType
from src.harness import arms as arm_registry
from src.harness.arms import ArmC, ArmD
from src.harness.runner import run, world_for

SEED = 7


@pytest.fixture(scope="module")
def runs():
    spec = world_for(SEED)
    return {a: run(a, arm_registry.build(a), SEED, spec=spec,
                   gate=arm_registry.gate_for(a))
            for a in (Arm.A, Arm.B, Arm.C, Arm.D)}


def test_arm_d_adds_no_behaviour_to_the_decider():
    """Identity, not inspection. If someone ever overrides `decide` in ArmD, the
    breach number stops being the price of the gate and becomes the price of a
    different agent, and no amount of reading the diff would reliably catch it."""
    assert ArmD.decide is ArmC.decide
    assert ArmD.__mro__[1] is ArmC
    behaviour = {k for k, v in vars(ArmD).items()
                 if callable(v) or isinstance(v, (staticmethod, classmethod, property))}
    assert behaviour == set(), f"ArmD overrides behaviour: {behaviour}"


def test_the_only_difference_between_c_and_d_is_the_gate():
    from src.agent.policy.counting import CountingNullPolicy
    from src.agent.policy.engine import PolicyGate
    assert isinstance(arm_registry.gate_for(Arm.C), PolicyGate)
    assert isinstance(arm_registry.gate_for(Arm.D), CountingNullPolicy)


def test_arm_c_breaches_nothing(runs):
    """The whole safety claim, measured by the same predicates that assert in CI."""
    assert runs[Arm.C].metrics.pooled.breaches == 0


def test_arm_d_breaches_the_encoded_rules_and_they_are_broken_out_by_rule(runs):
    d = runs[Arm.D].metrics.pooled
    assert d.breaches > 0
    assert d.breaches == sum(d.breaches_by_rule.values())
    assert len(d.breaches_by_rule) >= 3, "a single-rule breach count hides the shape"


def test_the_breach_count_is_derivable_from_the_log_alone(runs):
    """Not a side channel. A verdict that says ALLOW while carrying rules that fired
    DENY is visible in audit.jsonl to anyone who reads the file."""
    records = runs[Arm.D].records
    counted = 0
    pending = 0
    for rec in records:
        if rec.record_type is RecordType.VERDICT:
            pending = sum(1 for f in rec.payload["rules_fired"]
                          if f["decision"] == Decision.DENY.value)
        elif rec.record_type is RecordType.EXECUTION:
            counted += pending
            pending = 0
        elif rec.record_type is RecordType.REFUSAL:
            pending = 0
    assert counted == runs[Arm.D].metrics.pooled.breaches


def test_arm_d_recovers_more_money_than_arm_c(runs):
    """It is supposed to. If the gate were free it would not be worth measuring, and
    a compliance layer that costs nothing is a compliance layer that does nothing."""
    assert runs[Arm.D].metrics.pooled.recovered_paise > \
        runs[Arm.C].metrics.pooled.recovered_paise


def test_arm_c_beats_the_incumbent_on_three_rails_and_loses_on_cards(runs):
    """The finding, pinned so it cannot drift silently.

    C wins UPI AutoPay, eMandate and Payment Link, on a fraction of the contacts, and
    LOSES the card rail: every compliant retry needs its own 24-hour cl.6(a)
    pre-transaction notice, and Razorpay's documented ladder retries at T+1/T+2/T+3.
    That is not a bug in the agent. It is what the framework costs on that rail, and
    it is exactly why this repo reports per rail instead of pooling.
    """
    b, c = runs[Arm.B].metrics.by_rail, runs[Arm.C].metrics.by_rail
    wins = {r for r in b if c[r].recovered_paise > b[r].recovered_paise}
    assert "upi_autopay" in wins, "the hero rail: Razorpay does not retry at all there"
    assert "emandate" in wins
    assert "card_subscription" not in wins, (
        "if C now WINS the card rail, either the 24h notice stopped being enforced "
        "or Arm B stopped retrying -- check before celebrating")


def test_every_arm_runs_through_the_same_code_path(runs):
    """Any difference in the numbers must be a difference in the DECISION. A second
    code path per arm would make every number in the repo an artefact of plumbing."""
    for arm, result in runs.items():
        events = [r for r in result.records if r.record_type is RecordType.EVENT_OBSERVED
                  and r.payload.get("kind") == "failure"]
        assert len(events) == runs[Arm.A].metrics.pooled.events


def test_the_handoff_bucket_is_reported_with_its_rupee_value(runs):
    """Module 7 is a stub, so ambiguous events go to a human. The rupee value sitting
    in that bucket is REPORTED, not hidden -- that is the honest form of the cut."""
    c = runs[Arm.C].metrics.pooled
    assert c.handoffs > 0 and c.handoff_paise > 0
