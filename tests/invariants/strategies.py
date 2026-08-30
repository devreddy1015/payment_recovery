"""Hypothesis strategies shared by the invariant files.

The `ci` profile is derandomised at 500 examples: a repo whose headline claim is
determinism cannot have a nondeterministic test suite. Use `HYPOTHESIS_PROFILE=dev`
to hunt for new counterexamples.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from hypothesis import strategies as st

from src.core.enums import (
    ActionType,
    Channel,
    ChannelSeverity,
    ConsentBasis,
    ContractStatus,
    MandateState,
    MessageCategory,
    PaymentMethod,
    PreferenceStatus,
)
from src.core.types import IST, Money
from tests.factories import CID, EID, contact, customer, debit_proposal, event, proposal

START = datetime(2026, 9, 1, 0, 0, tzinfo=IST)

#: Every minute of a fortnight, so no window boundary can hide between samples.
instants = st.integers(min_value=0, max_value=14 * 24 * 60).map(
    lambda m: START + timedelta(minutes=m))

customers = st.builds(
    customer,
    consent_basis=st.sampled_from(list(ConsentBasis)),
    preference_status=st.sampled_from(list(PreferenceStatus)),
    contract_status=st.sampled_from(list(ContractStatus)),
    dispute_open=st.booleans(),
)

events = st.builds(
    event,
    method=st.sampled_from(list(PaymentMethod)),
    mandate_state=st.sampled_from(list(MandateState)),
    auth_attempts=st.integers(min_value=0, max_value=5),
    amount_paise=st.integers(min_value=9_900, max_value=5_000_000).map(Money),
    error_reason=st.sampled_from([
        "insufficient_funds", "mandate_expired", "mandate_cancelled",
        "mandate_not_active", "mandate_paused", "debit_instrument_blocked",
        "transaction_limit_exceeded", "bank_technical_error", "server_error",
        "payment_failed", "card_declined",
    ]),
)

_CONTACT_TYPES = [ActionType.SEND_MESSAGE, ActionType.SEND_PAYMENT_LINK,
                  ActionType.SEND_REAUTH_LINK, ActionType.SEND_PRE_DEBIT_NOTICE]

contact_proposals = st.builds(
    proposal,
    action_type=st.sampled_from(_CONTACT_TYPES),
    scheduled_at=instants,
    channel=st.sampled_from([Channel.SMS, Channel.WHATSAPP, Channel.EMAIL,
                             Channel.VOICE, Channel.HUMAN]),
    severity_rung=st.sampled_from(list(ChannelSeverity)),
    purpose=st.sampled_from(list(MessageCategory)),
    attempt_index=st.integers(min_value=0, max_value=6),
    body=st.sampled_from([
        None,
        "Namaste, aapka payment fail ho gaya. Kripya dobara koshish karein.",
        "Aapka subscription renew nahi hua. Update karein.",
        "Aaj hi pay karein aur 10% off paayein!",
        "Kadak Coffee Club ka payment pending hai",
        "Limited time offer, abhi upgrade now karein",
    ]),
)

debit_proposals = st.builds(
    debit_proposal,
    scheduled_at=instants,
    method=st.sampled_from(list(PaymentMethod)),
    amount_paise=st.integers(min_value=9_900, max_value=5_000_000).map(Money),
    attempt_index=st.integers(min_value=0, max_value=5),
)

proposals = st.one_of(contact_proposals, debit_proposals)

contact_records = st.builds(
    contact,
    at=instants,
    channel=st.sampled_from([Channel.SMS, Channel.WHATSAPP, Channel.EMAIL, Channel.HUMAN]),
    rung=st.sampled_from([ChannelSeverity.SMS, ChannelSeverity.WHATSAPP,
                          ChannelSeverity.HUMAN_HANDOFF]),
    cost=st.sampled_from([2, 25, 80, 5000]),
)
