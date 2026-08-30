"""I8 CONTENT_CLASS_INTEGRITY.

No message executes whose computed content class exceeds the consent basis available.

If the body contains a promotional token, the message reclassifies Service ->
Promotional under TCCCPR cl.(au) second proviso, verbatim: "if promotional content is
mixed with any type of Transactional or Service Message, such Message shall be
treated as a Promotional Message." Promotional needs explicit consent plus an
in-message opt-out, so a FULLY BLOCKED recipient on INFERRED consent yields DENY.

Any message more than 30 minutes after the triggering transaction is not
Transactional (cl.(bt)).

This is the only invariant where a model's word choice flips a compliance verdict.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from hypothesis import given, settings

from src.agent.policy.engine import decide_to_fixed_point
from src.agent.policy.rules import _contaminating_tokens
from src.core.config import load_policy
from src.core.enums import (
    ConsentBasis,
    ContractStatus,
    Decision,
    MessageCategory,
    PreferenceStatus,
    RuleName,
)
from tests.factories import DAY0, customer, event, history, proposal
from tests.invariants.strategies import START, contact_proposals, customers, events

LEXICON = load_policy()[RuleName.TCCCPR_PROMO_CONTAMINATION].params["promotional_lexicon"]


def test_promo_contamination_downgrades_consent_and_denies():
    """THE named case. A fully-blocked recipient, inferred consent, a service message
    with "10% off" welded on. The word 'off' flips the verdict."""
    blocked = customer(preference_status=PreferenceStatus.FULLY_BLOCKED,
                       consent_basis=ConsentBasis.INFERRED,
                       contract_status=ContractStatus.SUBSISTING)
    clean = proposal(body="Namaste Priya, aapka payment fail ho gaya. Kripya update karein.")
    dirty = clean.with_(body=clean.body + " Aur 10% off bhi!")

    assert decide_to_fixed_point(clean, event(), blocked, history(), DAY0).decision \
        is Decision.ALLOW, "a clean service message to a blocked number is PERMITTED"

    v = decide_to_fixed_point(dirty, event(), blocked, history(), DAY0)
    assert v.decision is Decision.DENY
    assert v.strictest is RuleName.TCCCPR_PROMO_CONTAMINATION
    assert "cl.(au)" in v.citation
    assert "PROMOTIONAL" in v.detail and "'off'" in v.detail


def test_transactional_window_expires_at_30_minutes():
    """A day-3 dunning message is CATEGORICALLY not transactional. Claiming otherwise
    is where the "we're exempt from DND" mistake comes from."""
    window = timedelta(minutes=int(
        load_policy()[RuleName.TCCCPR_TRANSACTIONAL_WINDOW]
        .params["transactional_window_minutes"]))
    for delta, still_transactional in ((window - timedelta(minutes=1), True),
                                       (window, True),
                                       (window + timedelta(minutes=1), False)):
        h = history(last_transaction_at=DAY0 - delta)
        p = proposal(purpose=MessageCategory.TRANSACTIONAL)
        v = decide_to_fixed_point(p, event(), customer(), h, DAY0)
        fired = {f.rule for f in v.rules_fired}
        assert (RuleName.TCCCPR_TRANSACTIONAL_WINDOW not in fired) is still_transactional
        if not still_transactional:
            assert v.effective_proposal.purpose is MessageCategory.SERVICE_INFERRED


@given(p=contact_proposals, cust=customers, ev=events)
@settings(max_examples=500)
def test_no_message_exceeds_the_consent_basis_available(p, cust, ev):
    """The general form. Whatever comes out of the gate, its FINAL content class is
    one the recipient's consent basis and preference status can carry."""
    v = decide_to_fixed_point(p, ev, cust, history(now=START), START)
    if not v.permits_action:
        return
    sent = v.effective_proposal
    body = " ".join([sent.body or "", *map(str, sent.slots.values())])
    effective = (MessageCategory.PROMOTIONAL
                 if _contaminating_tokens(body, LEXICON) else sent.purpose)

    if effective is MessageCategory.PROMOTIONAL:
        assert cust.preference_status is PreferenceStatus.UNREGISTERED
        assert cust.consent_basis is ConsentBasis.EXPLICIT
    elif effective is MessageCategory.SERVICE_EXPLICIT:
        assert cust.consent_basis is ConsentBasis.EXPLICIT
        assert cust.preference_status is not PreferenceStatus.FULLY_BLOCKED
    elif effective is MessageCategory.SERVICE_INFERRED:
        assert cust.contract_status is ContractStatus.SUBSISTING, (
            "inferred consent subsists only while the contract subsists")


def test_a_blanket_dnd_deny_would_be_factually_wrong():
    """The negative that keeps the rule honest. Post-February-2025, FULLY BLOCKED
    blocks only service messages REQUIRING EXPLICIT CONSENT plus promotional. TRAI's
    explanatory memorandum para 39 names "EMI reminders, periodic balance alerts" as
    inferred-consent service messages valid for the duration of the contract.

    If this test ever starts failing because someone "tightened" the rule, Arm C's
    recovery numbers will collapse and it will look like a bug in the simulator."""
    blocked = customer(preference_status=PreferenceStatus.FULLY_BLOCKED,
                       consent_basis=ConsentBasis.INFERRED)
    v = decide_to_fixed_point(proposal(), event(), blocked, history(), DAY0)
    assert v.decision is Decision.ALLOW


@pytest.mark.parametrize("token", sorted(LEXICON))
def test_every_token_in_the_lexicon_actually_contaminates(token):
    """A lexicon entry that never fires is decoration."""
    blocked = customer(preference_status=PreferenceStatus.FULLY_BLOCKED)
    p = proposal(body=f"aapka payment fail ho gaya, {token} available hai")
    v = decide_to_fixed_point(p, event(), blocked, history(), DAY0)
    assert v.decision is Decision.DENY, f"{token!r} did not contaminate"


def test_contamination_is_case_insensitive_and_matches_whole_words_only():
    blocked = customer(preference_status=PreferenceStatus.FULLY_BLOCKED)
    assert decide_to_fixed_point(proposal(body="10% OFF aaj hi"), event(), blocked,
                                 history(), DAY0).decision is Decision.DENY
    assert decide_to_fixed_point(proposal(body="Kadak Coffee Club se payment"),
                                 event(), blocked, history(), DAY0).decision \
        is Decision.ALLOW
