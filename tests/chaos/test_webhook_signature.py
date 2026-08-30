"""Chaos fault 2: a rotated webhook signing secret.

`X-Razorpay-Signature` is HMAC-SHA256 over the RAW body. Razorpay's docs say, in
those words, "Do not parse or cast the webhook request body".

Rotation is a first-class case: Razorpay retries for 24 hours, so a retry that arrives
after a rotation was signed with the OLD secret and is GENUINE. Rejecting it loses a
real event; accepting it silently loses the ability to say which key it matched. The
audit record carries the answer.
"""

from __future__ import annotations

import json

import pytest

from src.audit.webhook import sign, verify

CURRENT = b"whsec_current_2026"
PREVIOUS = b"whsec_previous_2025"
RING = [("current", CURRENT), ("previous", PREVIOUS)]

BODY = json.dumps({"event": "payment.failed", "payload": {"payment": {
    "entity": {"id": "pay_1", "amount": 499900, "error_reason": "insufficient_funds"}}}},
    separators=(",", ":")).encode()


def test_a_correctly_signed_body_verifies():
    v = verify(BODY, sign(CURRENT, BODY), RING)
    assert v.ok and v.matched == "current"


def test_a_retry_signed_with_the_rotated_out_secret_still_verifies():
    v = verify(BODY, sign(PREVIOUS, BODY), RING)
    assert v.ok and v.matched == "previous", (
        "Razorpay retries for 24h; a retry signed with the old secret is genuine")


def test_a_body_signed_with_neither_secret_is_rejected():
    v = verify(BODY, sign(b"whsec_attacker", BODY), RING)
    assert not v.ok and v.matched == ""


def test_one_flipped_byte_in_the_body_fails_verification():
    tampered = BODY.replace(b"499900", b"499901")
    assert not verify(tampered, sign(CURRENT, BODY), RING).ok


def test_reserialising_the_body_breaks_verification_which_is_why_we_take_bytes():
    """"Do not parse or cast the webhook request body." A re-serialised body differs
    in key order and separators, so it will not verify -- and that failure looks
    exactly like a rotated secret rather than like a bug in our own code."""
    reserialised = json.dumps(json.loads(BODY)).encode()      # note: default separators
    assert reserialised != BODY
    assert not verify(reserialised, sign(CURRENT, BODY), RING).ok


def test_verify_refuses_a_parsed_body_outright():
    with pytest.raises(TypeError, match="RAW body"):
        verify(json.loads(BODY), sign(CURRENT, BODY), RING)      # type: ignore[arg-type]


def test_the_verification_result_is_recorded_as_provenance():
    """An unverified event that was processed anyway must be visible in the log AS an
    unverified event. Silence is the failure mode that matters here."""
    p = verify(BODY, "deadbeef", RING).as_provenance()
    assert p["signature_ok"] is False and p["signature_key"] == ""
    assert "no key in a ring of 2" in p["signature_detail"]
