"""Tier 0: a deterministic classifier keyed on the FOUR-TUPLE
(method, error_source, error_step, error_reason).

Keying on `error_reason` alone is the tell of a project that has not read the docs.
Razorpay documents the source and step enums **per payment method** -- cards get
`issuer_bank`; UPI adds `customer_psp`, `network`, `beneficiary_bank`; eMandate adds
`bank` -- so the same reason string means different things at different steps.

The classifier TOLERATES out-of-enum values rather than asserting on them. Razorpay's
own `payment.failed` netbanking sample carries `error_source: "bank"`, which is not
in the documented netbanking source list. A classifier that raises on its vendor's
own sample payload is not robust, it is brittle with good intentions.

Zero tokens. Zero model calls. This is the cheap layer and it is meant to be.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.core.enums import (
    AMBIGUOUS_REASONS,
    ErrorReason,
    ErrorSource,
    ErrorStep,
    FailureReason,
    MandateState,
    PaymentMethod,
)
from src.core.types import FailureEvent

VERSION = "tier0.v3"

#: The documented reason -> classification map. Terminal mandate states are folded
#: into MANDATE_DEAD because Razorpay documents ONE remedy for all of them:
#: "Create a new mandate with the customer."
_BY_REASON = {
    ErrorReason.INSUFFICIENT_FUNDS: FailureReason.INSUFFICIENT_FUNDS,
    ErrorReason.MANDATE_PAUSED: FailureReason.MANDATE_PAUSED,
    ErrorReason.MANDATE_EXPIRED: FailureReason.MANDATE_DEAD,
    ErrorReason.MANDATE_CANCELLED: FailureReason.MANDATE_DEAD,
    ErrorReason.MANDATE_NOT_ACTIVE: FailureReason.MANDATE_DEAD,
    ErrorReason.DEBIT_INSTRUMENT_BLOCKED: FailureReason.INSTRUMENT_BLOCKED,
    ErrorReason.TRANSACTION_LIMIT_EXCEEDED: FailureReason.LIMIT_EXCEEDED,
    ErrorReason.BANK_TECHNICAL_ERROR: FailureReason.ISSUER_DOWN,
    # "Technical error at Razorpay's server" -- diagnostic, and NOT ambiguous.
    ErrorReason.SERVER_ERROR: FailureReason.PLATFORM_ERROR,
}

#: Sources that mean "the bank, not the customer". Includes the out-of-enum "bank"
#: that Razorpay's own netbanking sample carries.
_BANK_SOURCES = frozenset({
    ErrorSource.ISSUER_BANK.value, ErrorSource.BANK.value, "bank",
    "beneficiary_bank", "customer_psp", "network",
})


@dataclass(frozen=True, slots=True)
class Classification:
    reason: FailureReason
    #: The exact 4-tuple the decision was keyed on, carried into the audit record so
    #: `recovery replay` can show WHY, not just WHAT.
    key: tuple[str, str, str, str]
    detail: str
    #: True when the vendor itself says it does not know. Not a confidence score:
    #: a documented fact about the payload.
    vendor_says_unknown: bool = False
    out_of_enum_source: bool = False

    @property
    def is_ambiguous(self) -> bool:
        return self.reason is FailureReason.AMBIGUOUS


def classify(event: FailureEvent) -> Classification:
    key = (event.method.value, event.error_source, event.error_step, event.error_reason)
    out_of_enum = event.error_source not in {s.value for s in ErrorSource}

    if event.error_reason in {r.value for r in AMBIGUOUS_REASONS}:
        # Razorpay, verbatim, on payment_failed and card_declined: "Razorpay may not
        # have access to specific details regarding the failure reason, as customer
        # banks typically do not provide such information." Escalating what the
        # vendor documents as unknowable beats a model guessing.
        return Classification(
            FailureReason.AMBIGUOUS, key,
            f"{event.error_reason} is one of the four documented catch-alls",
            vendor_says_unknown=True, out_of_enum_source=out_of_enum)

    reason_enum = event.reason_enum
    if reason_enum is not None and reason_enum in _BY_REASON:
        reason = _BY_REASON[reason_enum]
        # The 4-tuple, not the reason alone. A bank technical error reported at
        # payment_initiation is a platform problem; at authorization it is the bank's.
        if reason is FailureReason.ISSUER_DOWN \
                and event.error_source not in _BANK_SOURCES:
            reason = FailureReason.PLATFORM_ERROR
        if reason is FailureReason.MANDATE_DEAD \
                and event.mandate_state is MandateState.PAUSED:
            reason = FailureReason.MANDATE_PAUSED
        return Classification(
            reason, key,
            f"{event.method.value}/{event.error_source}/{event.error_step}/"
            f"{event.error_reason}", out_of_enum_source=out_of_enum)

    # A reason string outside our closed enum. Razorpay documents 123 rows; we key on
    # the ones with a documented remedy and escalate the rest rather than guessing.
    if event.mandate_state.value in ("expired", "cancelled", "not_active"):
        return Classification(FailureReason.MANDATE_DEAD, key,
                              f"unmapped reason, but mandate_state="
                              f"{event.mandate_state.value} is terminal",
                              out_of_enum_source=out_of_enum)
    return Classification(FailureReason.AMBIGUOUS, key,
                          f"{event.error_reason!r} is outside the mapped reason set",
                          vendor_says_unknown=False, out_of_enum_source=out_of_enum)
