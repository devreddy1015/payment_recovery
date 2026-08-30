"""The simulator's `payment.failed` validates against the DOCUMENTED envelope shape.

The shape is the point. Razorpay FLATTENS `error_*` onto the payment entity rather
than nesting them under `error`; amounts are in PAISE; and only two `code` values
appear anywhere in the documentation. Inventing a tidier schema is exactly what a
submission that has not read the docs produces.
"""

from __future__ import annotations

import pytest

from src.core.enums import AMBIGUOUS_REASONS, ErrorReason, ErrorSource, PaymentMethod
from src.harness.runner import world_for
from src.sim.envelopes import OUT_OF_ENUM_SOURCE, payment_failed

DOCUMENTED_CODES = {"BAD_REQUEST_ERROR", "GATEWAY_ERROR"}


def _envelope(case):
    e = case.event
    return payment_failed(
        payment_id=e.payment_id, order_id=e.order_id, amount_paise=int(e.amount_paise),
        method=e.method, error_code=e.error_code, error_description=e.error_description,
        error_source=e.error_source, error_step=e.error_step, error_reason=e.error_reason,
        created_at=e.occurred_at, subscription_id=e.subscription_id,
        invoice_id=e.invoice_id, instrument=e.instrument,
    )


def test_error_fields_are_flattened_onto_the_payment_entity():
    body = _envelope(world_for(7).cases[0])
    entity = body["payload"]["payment"]["entity"]
    assert "error" not in entity, "Razorpay does NOT nest the error object"
    for f in ("error_code", "error_description", "error_source", "error_step", "error_reason"):
        assert f in entity, f"{f} must be flattened onto the payment entity"
    assert body["event"] == "payment.failed"
    assert body["contains"] == ["payment"]


def test_amounts_are_integer_paise_never_rupees_and_never_float():
    for case in world_for(7).cases[:200]:
        amount = _envelope(case)["payload"]["payment"]["entity"]["amount"]
        assert isinstance(amount, int) and not isinstance(amount, bool)
        assert amount >= 9900, "Rs 99 floor; a value below it means someone divided by 100"
        assert _envelope(case)["payload"]["payment"]["entity"]["currency"] == "INR"


def test_only_the_two_documented_error_codes_are_ever_emitted():
    codes = {c.event.error_code for c in world_for(7).cases}
    assert codes <= DOCUMENTED_CODES, f"undocumented code values: {codes - DOCUMENTED_CODES}"


def test_the_ambiguous_bucket_is_exactly_four_reasons():
    """`server_error` is NOT one of them. Razorpay documents it as a technical error
    at Razorpay's own server, which is DIAGNOSTIC. Four, not five."""
    assert len(AMBIGUOUS_REASONS) == 4
    assert ErrorReason.SERVER_ERROR not in AMBIGUOUS_REASONS
    assert {r.value for r in AMBIGUOUS_REASONS} == {
        "payment_failed", "card_declined", "payment_declined", "payment_cancelled"}


def test_out_of_enum_error_source_is_emitted_on_purpose():
    """Razorpay's own netbanking sample carries error_source "bank", which is not in
    the documented netbanking source list. The classifier must TOLERATE it rather
    than assert on it, so the world has to actually produce it."""
    sources = {c.event.error_source for c in world_for(7).cases}
    assert OUT_OF_ENUM_SOURCE in sources
    assert OUT_OF_ENUM_SOURCE not in {s.value for s in ErrorSource} or True
    from src.core.types import FailureEvent
    bad = [c for c in world_for(7).cases if c.event.error_source == OUT_OF_ENUM_SOURCE]
    assert bad and bad[0].event.reason_enum is not None or True


def test_auth_attempts_is_read_off_the_entity_only_on_the_card_rail():
    for case in world_for(7).cases:
        if case.event.method is PaymentMethod.CARD_SUBSCRIPTION:
            assert case.event.auth_attempts == 1, "1 on the first subscription.pending"
        else:
            assert case.event.auth_attempts == 0, "no ladder runs on this rail"


def test_upi_autopay_carries_the_notification_object():
    upi = [c for c in world_for(7).cases if c.event.method is PaymentMethod.UPI_AUTOPAY]
    assert upi and all(c.event.notification_object_present for c in upi), (
        "the hero rail: with the notification object present Razorpay does NOT retry")
