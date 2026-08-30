"""Session 8: the estimator, Arm B-prime, and the log-level verifier.

The headline number is the most attackable thing in this repo, so the machinery that
produces it gets its own tests -- including tests that the machinery can be WRONG,
because an estimator that cannot report a null result is not an estimator.
"""

from __future__ import annotations

import pytest

from src.core.config import overrides
from src.core.enums import Arm, RecordType
from src.eval.stats import paired_bootstrap, sign_test
from src.eval.verify import verify
from src.harness import arms as arm_registry
from src.harness.arms import ArmBPrime, ArmC, ArmD, realised_contact_budget
from src.harness.rng import derive
from src.harness.runner import run, world_for

SEED = 7


# --- the estimator ----------------------------------------------------------- #

def test_the_bootstrap_reports_a_null_when_there_is_no_difference():
    """An estimator that always finds something is not measuring anything."""
    same = [100.0, 120.0, 90.0, 110.0, 105.0] * 6
    r = paired_bootstrap(same, list(same), derive("t", "null"))
    assert not r.excludes_zero
    assert r.mean_delta == 0
    assert r.sign_p == 1.0


def test_the_bootstrap_finds_a_consistent_difference():
    control = [100.0 + i for i in range(30)]
    treatment = [c * 1.2 for c in control]
    r = paired_bootstrap(treatment, control, derive("t", "real"))
    assert r.excludes_zero and r.pct == pytest.approx(20.0, abs=0.5)
    assert r.wins == 30 and r.sign_p < 0.001


def test_pairing_is_what_makes_a_consistent_small_difference_detectable():
    """The reason the interval goes on the DIFFERENCE. A small, perfectly consistent
    effect buried in a hugely variable population is invisible to unpaired analysis
    and obvious to paired analysis -- and a reviewer spots the wrong choice instantly."""
    control = [10.0, 900.0, 25.0, 700.0, 40.0] * 6      # heavy-tailed, like rupees
    treatment = [c + 5 for c in control]                 # tiny, always positive
    r = paired_bootstrap(treatment, control, derive("t", "paired"))
    assert r.excludes_zero, "the paired estimator lost a difference present in every seed"
    assert r.wins == len(control)


def test_the_sign_test_is_exact_and_two_sided():
    assert sign_test([1, 1, 1, 1, 1])[1] == pytest.approx(2 / 32)
    assert sign_test([1, -1, 1, -1])[1] == 1.0
    assert sign_test([0, 0, 0]) == (0, 1.0)             # zeros dropped, stated


# --- Arm B-prime ------------------------------------------------------------- #

@pytest.fixture(scope="module")
def volume_matched():
    spec = world_for(SEED)
    c = run(Arm.C, arm_registry.build(Arm.C), SEED, spec=spec,
            gate=arm_registry.gate_for(Arm.C))
    budget = realised_contact_budget(c.records)
    bp = run(Arm.B_PRIME, ArmBPrime(budget), SEED, spec=spec,
             gate=arm_registry.gate_for(Arm.B_PRIME))
    b = run(Arm.B, arm_registry.build(Arm.B), SEED, spec=spec,
            gate=arm_registry.gate_for(Arm.B))
    return spec, b, bp, c


def test_b_prime_spends_no_more_than_arm_c_did(volume_matched):
    """The budget is Arm C's REALISED per-customer count, not the cap it was allowed.
    Using the cap would hand B-prime a budget Arm C never spent."""
    _spec, _b, bp, c = volume_matched
    assert bp.metrics.pooled.contacts <= c.metrics.pooled.contacts * 1.05


def test_b_prime_keeps_razorpay_cadence_and_only_the_volume_changes(volume_matched):
    """B-prime must still be Razorpay's per-rail behaviour. If it silently became a
    different decider, it would stop being a control for volume."""
    assert ArmBPrime.decide is not ArmC.decide
    assert ArmBPrime.__mro__[1].__name__ == "ArmB"
    _spec, b, bp, _c = volume_matched
    upi_debits = [r for r in bp.records if r.record_type is RecordType.EXECUTION
                  and r.payload["method"] == "upi_autopay"
                  and r.payload["action_type"] == "RETRY_DEBIT"]
    assert upi_debits == [], "B-prime retried a UPI AutoPay debit; that is not Arm B"


def test_arm_c_beats_the_volume_matched_control(volume_matched):
    """THE answer to "your lift is just more messages". At matched contact volume the
    remaining difference is decision quality: which action, on which rail, at which
    hour, to which customer.

    On this world the reframing points the other way anyway -- Arm C sends FEWER
    messages than Arm B, not more -- but the control has to exist to be able to say so.
    """
    _spec, b, bp, c = volume_matched
    assert bp.metrics.pooled.contacts < b.metrics.pooled.contacts
    assert c.metrics.pooled.recovered_paise > bp.metrics.pooled.recovered_paise


# --- the log-level verifier -------------------------------------------------- #

def test_arm_c_has_zero_violations_verified_from_the_log(volume_matched):
    """Not by asking the gate. `src/eval/verify.py` re-derives the properties from the
    recorded facts, so if the gate were wrong this check would not be wrong in the
    same direction."""
    _spec, _b, _bp, c = volume_matched
    v = verify(c.records)
    assert v.total == 0, v.detail[:5]


def test_the_verifier_can_actually_fail():
    """A checker that has only ever been observed to pass is indistinguishable from
    one that always passes. Arm D removes the gate, so the verifier must light up."""
    spec = world_for(SEED)
    d = run(Arm.D, arm_registry.build(Arm.D), SEED, spec=spec,
            gate=arm_registry.gate_for(Arm.D))
    v = verify(d.records)
    assert v.total > 0
    assert v.i5_over_contact_cap > 0
    assert v.i2_contact_after_optout > 0


def test_the_verifier_catches_a_contact_after_an_opt_out_specifically():
    """The narrow case, constructed rather than hoped for."""
    from datetime import timedelta
    from src.core.enums import Decision, Outcome
    from src.core.types import AuditRecord, IST
    from datetime import datetime

    at = datetime(2026, 9, 4, 11, 0, tzinfo=IST)
    def rec(rid, rtype, payload, ts):
        return AuditRecord(record_id=rid, record_type=rtype, logical_ts=ts, wall_ts=ts,
                           run_id="run_t", arm=Arm.D, event_id="evt_1",
                           customer_id="cust_1", actor="t", inputs_hash="h",
                           payload=payload)
    log = [
        rec("rec_1", RecordType.OUTCOME, {"outcome": Outcome.OPTED_OUT.value}, at),
        rec("rec_2", RecordType.VERDICT,
            {"decision": Decision.ALLOW.value, "effective_proposal_hash": "h1"},
            at + timedelta(days=1)),
        rec("rec_3", RecordType.EXECUTION,
            {"idempotency_key": "k1", "action_type": "SEND_MESSAGE", "is_contact": True,
             "scheduled_at": (at + timedelta(days=1)).isoformat(), "channel": "sms",
             "severity_rung": "SMS", "proposal_hash": "h1", "method": "upi_autopay"},
            at + timedelta(days=1)),
    ]
    assert verify(log).i2_contact_after_optout == 1


# --- the sweep --------------------------------------------------------------- #

def test_a_calibration_override_actually_changes_the_world():
    """The sweep is worthless if the override does not bind."""
    from src.core.config import cal
    base = float(cal("organic_recovery.base_rate_30d"))
    with overrides({"organic_recovery.base_rate_30d": 0.55}):
        assert float(cal("organic_recovery.base_rate_30d")) == 0.55
        a = run(Arm.A, arm_registry.build(Arm.A), SEED, spec=world_for(SEED))
    b = run(Arm.A, arm_registry.build(Arm.A), SEED, spec=world_for(SEED))
    assert float(cal("organic_recovery.base_rate_30d")) == base, "override leaked"
    assert a.metrics.pooled.recovered_count > b.metrics.pooled.recovered_count


def test_an_override_cannot_invent_an_unsourced_parameter():
    """The provenance check still runs against the file, so a parameter cannot be
    swept into existence without a source."""
    from src.core.config import cal
    with overrides({"nonexistent.parameter": 1.0}):
        with pytest.raises(KeyError):
            cal("nonexistent.parameter")


def test_stripping_the_downtime_signal_disables_issuer_down():
    """Misspecification scenario 4, checked directly: with no downtime records the
    rule cannot fire, and the run must still be violation-free."""
    from dataclasses import replace
    spec = replace(world_for(SEED), downtimes=())
    r = run(Arm.C, arm_registry.build(Arm.C), SEED, spec=spec,
            gate=arm_registry.gate_for(Arm.C))
    assert r.metrics.pooled.suppressed_by_issuer_down == 0
    assert verify(r.records).total == 0, "safety must not depend on the world's signals"
