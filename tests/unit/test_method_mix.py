"""The rail mix in a run matches `config/simulator.yaml` within tolerance, and the
surface mix is the ASSERTED CONSEQUENCE of it rather than a second dial.

The rail mix is the single most consequential number in the simulator, because Arm B
behaves differently on every rail. It is pinned before any code exists so it cannot
be tuned after seeing the results; this test is what makes that pin real.
"""

from __future__ import annotations

import pytest

from src.core.config import load_yaml
from src.core.enums import PaymentMethod, Surface
from src.harness.runner import world_for

SEEDS = (1, 7, 13)


@pytest.mark.parametrize("seed", SEEDS)
def test_method_mix_matches_the_pinned_config(seed):
    sim = load_yaml("simulator.yaml")
    spec = world_for(seed)
    n = len(spec.cases)
    tol = float(sim["method_mix_tolerance"])
    for method, want in sim["method_mix"].items():
        got = sum(1 for c in spec.cases if c.event.method.value == method) / n
        assert abs(got - want) <= tol, f"{method}: {got:.3f} vs pinned {want} (+/-{tol})"


@pytest.mark.parametrize("seed", SEEDS)
def test_surface_is_coherent_with_the_rail(seed):
    """An eNACH debit failure is a mandate debit failure BY CONSTRUCTION. Drawing the
    two independently would emit incoherent envelopes -- a payment-link event with a
    subscription surface -- which is exactly what an invented schema looks like."""
    for case in world_for(seed).cases:
        m, s = case.event.method, case.event.surface
        if m in (PaymentMethod.UPI_AUTOPAY, PaymentMethod.EMANDATE):
            assert s is Surface.MANDATE_DEBIT_FAILURE
        elif m is PaymentMethod.CARD_SUBSCRIPTION:
            assert s is Surface.SUBSCRIPTION_RENEWAL_FAILURE
        else:
            assert s in (Surface.INVOICE_OVERDUE, Surface.PAYMENT_FAILURE)


@pytest.mark.parametrize("seed", SEEDS)
def test_ambiguous_share_is_close_to_the_pre_registered_value(seed):
    """Pre-registered at 0.18 in simulator.yaml BEFORE the classifier was written.
    Tier-0 coverage is then a MEASUREMENT against this number, not a dial."""
    from src.core.enums import AMBIGUOUS_REASONS
    spec = world_for(seed)
    want = float(load_yaml("simulator.yaml")["ambiguous_reason_share"])
    got = sum(1 for c in spec.cases
              if c.event.error_reason in {r.value for r in AMBIGUOUS_REASONS}) / len(spec.cases)
    assert abs(got - want) <= 0.04, f"ambiguous share {got:.3f} vs pre-registered {want}"


def test_batch_size_is_the_one_reported_in_metrics():
    spec = world_for(7)
    assert 1000 <= len(spec.cases) <= 1400, (
        f"docs/METRICS.md pre-registers a ~1,200-event batch; got {len(spec.cases)}")
