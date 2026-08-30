"""Byte-shaped REAL Razorpay webhook envelopes.

The shape is the point. Razorpay FLATTENS the error fields onto the payment entity
as error_code / error_description / error_source / error_step / error_reason rather
than nesting them under `error`, amounts are in PAISE, and `auth_attempts` is read
off the subscription entity. Inventing a tidier schema is exactly what a submission
that has not read the docs produces.

Only two `code` values appear in Razorpay's documentation: BAD_REQUEST_ERROR and
GATEWAY_ERROR. There is no documented three-value enum.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

from src.core.enums import ErrorReason, ErrorSource, ErrorStep, FailureReason, PaymentMethod

#: reason -> (error_reason, error_source, error_step, error_code, description)
#: The descriptions are Razorpay's own remedy vocabulary where it exists.
REASON_ENVELOPE: Mapping[FailureReason, tuple[str, str, str, str, str]] = {
    FailureReason.INSUFFICIENT_FUNDS: (
        ErrorReason.INSUFFICIENT_FUNDS.value, ErrorSource.CUSTOMER.value,
        ErrorStep.PAYMENT_DEBIT_RESPONSE.value, "BAD_REQUEST_ERROR",
        "Your payment failed due to insufficient funds in the account.",
    ),
    FailureReason.MANDATE_PAUSED: (
        ErrorReason.MANDATE_PAUSED.value, ErrorSource.CUSTOMER.value,
        ErrorStep.PAYMENT_INITIATION.value, "BAD_REQUEST_ERROR",
        "The mandate is paused. Ask the customer to resume the mandate and retry.",
    ),
    FailureReason.MANDATE_DEAD: (
        ErrorReason.MANDATE_EXPIRED.value, ErrorSource.BUSINESS.value,
        ErrorStep.PAYMENT_INITIATION.value, "BAD_REQUEST_ERROR",
        "The mandate is no longer active. Create a new mandate with the customer.",
    ),
    FailureReason.INSTRUMENT_BLOCKED: (
        ErrorReason.DEBIT_INSTRUMENT_BLOCKED.value, ErrorSource.ISSUER_BANK.value,
        ErrorStep.PAYMENT_AUTHORIZATION.value, "BAD_REQUEST_ERROR",
        "The debit instrument is blocked by the issuing bank.",
    ),
    FailureReason.LIMIT_EXCEEDED: (
        ErrorReason.TRANSACTION_LIMIT_EXCEEDED.value, ErrorSource.CUSTOMER.value,
        ErrorStep.PAYMENT_AUTHORIZATION.value, "BAD_REQUEST_ERROR",
        "The transaction limit was exceeded. Reach out to the customer to collect the amount.",
    ),
    FailureReason.ISSUER_DOWN: (
        ErrorReason.BANK_TECHNICAL_ERROR.value, ErrorSource.ISSUER_BANK.value,
        ErrorStep.PAYMENT_AUTHORIZATION.value, "GATEWAY_ERROR",
        "Payment processing failed due to a technical error at the bank.",
    ),
    FailureReason.PLATFORM_ERROR: (
        ErrorReason.SERVER_ERROR.value, ErrorSource.RAZORPAY.value,
        ErrorStep.PAYMENT_INITIATION.value, "GATEWAY_ERROR",
        "Technical error at Razorpay's server.",
    ),
}

#: Reasons whose mandate_state must be terminal when they are emitted.
MANDATE_DEAD_REASONS: tuple[str, ...] = (
    ErrorReason.MANDATE_EXPIRED.value,
    ErrorReason.MANDATE_CANCELLED.value,
    ErrorReason.MANDATE_NOT_ACTIVE.value,
)

#: Razorpay's own netbanking sample carries error_source "bank", which is NOT in the
#: documented netbanking source list. We emit it deliberately so the classifier has
#: to tolerate it rather than assert on it.
OUT_OF_ENUM_SOURCE = "bank"


def payment_failed(
    *,
    payment_id: str,
    order_id: str,
    amount_paise: int,
    method: PaymentMethod,
    error_code: str,
    error_description: str,
    error_source: str,
    error_step: str,
    error_reason: str,
    created_at: datetime,
    subscription_id: str | None = None,
    invoice_id: str | None = None,
    instrument: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """The `payment.failed` webhook body, as Razorpay actually sends it."""
    entity: dict[str, Any] = {
        "id": payment_id,
        "entity": "payment",
        "amount": amount_paise,          # PAISE. 50000 means Rs 500.
        "currency": "INR",
        "status": "failed",
        "order_id": order_id,
        "method": method.value,
        "captured": False,
        "created_at": int(created_at.timestamp()),
        # FLATTENED onto the payment entity, not nested under "error".
        "error_code": error_code,
        "error_description": error_description,
        "error_source": error_source,
        "error_step": error_step,
        "error_reason": error_reason,
    }
    if instrument:
        entity.update({k: v for k, v in instrument.items() if k in ("bank", "vpa", "wallet")})
    if subscription_id:
        entity["subscription_id"] = subscription_id
    if invoice_id:
        entity["invoice_id"] = invoice_id
    return {
        "entity": "event",
        "account_id": "acc_ControlArmDemo",
        "event": "payment.failed",
        "contains": ["payment"],
        "payload": {"payment": {"entity": entity}},
        "created_at": int(created_at.timestamp()),
    }


def subscription_event(
    *, event: str, subscription_id: str, auth_attempts: int, status: str,
    charge_at: datetime, created_at: datetime,
) -> dict[str, Any]:
    """`subscription.pending` / `.halted` / `.charged`.

    `auth_attempts` is 1 on the first `subscription.pending` and 4 on
    `subscription.halted`. We read it off the entity; we never count it privately.
    """
    return {
        "entity": "event",
        "event": event,
        "contains": ["subscription"],
        "payload": {"subscription": {"entity": {
            "id": subscription_id,
            "entity": "subscription",
            "status": status,
            "auth_attempts": auth_attempts,
            "charge_at": int(charge_at.timestamp()),
        }}},
        "created_at": int(created_at.timestamp()),
    }


def downtime_event(
    *, status: str, downtime_id: str, method: PaymentMethod, severity: str,
    instrument: Mapping[str, str], begin: datetime, created_at: datetime,
) -> dict[str, Any]:
    """`payment.downtime.started` / `.updated` / `.resolved`.

    Per-instrument granularity is the whole value of this side-channel: bank,
    issuer, network, psp (including bhim), vpa_handle, card_type, flow.
    """
    return {
        "entity": "event",
        "event": f"payment.downtime.{status}",
        "contains": ["payment.downtime"],
        "payload": {"payment.downtime": {"entity": {
            "id": downtime_id,
            "entity": "payment.downtime",
            "method": method.value,
            "begin": int(begin.timestamp()),
            "status": status,
            "severity": severity,
            "scheduled": False,
            "instrument": dict(instrument),
        }}},
        "created_at": int(created_at.timestamp()),
    }


def invoice_expired(*, invoice_id: str, amount_paise: int, created_at: datetime) -> dict[str, Any]:
    return {
        "entity": "event",
        "event": "invoice.expired",
        "contains": ["invoice"],
        "payload": {"invoice": {"entity": {
            "id": invoice_id, "entity": "invoice", "amount": amount_paise,
            "currency": "INR", "status": "expired",
        }}},
        "created_at": int(created_at.timestamp()),
    }


def payment_link_paid(*, link_id: str, amount_paise: int, created_at: datetime) -> dict[str, Any]:
    return {
        "entity": "event",
        "event": "payment_link.paid",
        "contains": ["payment_link"],
        "payload": {"payment_link": {"entity": {
            "id": link_id, "entity": "payment_link", "amount": amount_paise,
            "currency": "INR", "status": "paid",
        }}},
        "created_at": int(created_at.timestamp()),
    }
