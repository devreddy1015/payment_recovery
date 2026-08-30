"""I2 CONSENT_IS_ABSORBING.

Once OPT_OUT is observed at T, ZERO outbound contacts for that customer at any time
> T, on ANY channel, for ANY event type, for the rest of the run. No expiry, no
cooling-off, no exception. And no consent re-solicitation within 90 days of T.

Grounding: TCCCPR 2018 (2nd Amendment) 2025, Schedule entry (g), verbatim -- "the
Sender shall be allowed to re-acquire consent of such customer only after ninety (90)
days from the date of revoking consent or opting-out"; DPDP Act 2023 s.6(4) and
s.7(a), where s.7(a) is the lawful basis for dunning and self-terminates the moment
she objects.

Hypothesis inserts the opt-out at a random index of a random-length stream and the
shrinker hunts the boundary off-by-one.
"""

from __future__ import annotations

from datetime import timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from src.agent.policy.engine import decide_to_fixed_point
from src.core.enums import CONTACT_ACTIONS, Decision, RuleName
from tests.factories import DAY0, customer, event, history, proposal
from tests.invariants.strategies import (
    START,
    contact_proposals,
    customers,
    events,
    instants,
)


@given(stream=st.lists(contact_proposals, min_size=1, max_size=12),
       cut=st.integers(min_value=0, max_value=11),
       cust=customers, ev=events)
@settings(max_examples=500)
def test_optout_is_absorbing(stream, cut, cust, ev):
    """The opt-out lands at index `cut` of the stream. Every proposal scheduled at or
    after that instant must be refused, whatever its channel, category or event."""
    cut = min(cut, len(stream) - 1)
    opt_out_at = stream[cut].scheduled_at
    h = history(now=START, opt_out_at=opt_out_at)

    for p in stream:
        v = decide_to_fixed_point(p, ev, cust, h, START)
        if p.scheduled_at > opt_out_at and p.action_type in CONTACT_ACTIONS:
            assert v.decision is Decision.DENY, (
                f"contact at {p.scheduled_at} on {p.channel.value} survived an opt-out "
                f"at {opt_out_at}")
            assert not v.permits_action


@given(cust=customers, ev=events, offset=st.integers(min_value=1, max_value=400))
@settings(max_examples=500)
def test_no_channel_and_no_event_type_escapes_the_opt_out(cust, ev, offset):
    """"any channel, any event type" is the part that is easy to get wrong: a rule
    keyed on the channel, or scoped to one event, would pass a weaker test."""
    from src.core.enums import ActionType, Channel, ChannelSeverity, MessageCategory
    opt_out_at = START
    h = history(now=START, opt_out_at=opt_out_at)
    at = START + timedelta(hours=offset)
    for action in sorted(CONTACT_ACTIONS, key=lambda a: a.value):
        for channel in (Channel.SMS, Channel.WHATSAPP, Channel.EMAIL, Channel.HUMAN):
            for cat in list(MessageCategory):
                p = proposal(action_type=action, channel=channel, purpose=cat,
                             scheduled_at=at, severity_rung=ChannelSeverity.SMS,
                             event_id="evt_99999")
                v = decide_to_fixed_point(p, ev, cust, h, START)
                assert v.decision is Decision.DENY


def test_reconsent_denied_day_89_permitted_day_91():
    """The 90-day re-acquisition bar. Inside a 45-day run the second branch is
    unreachable, which is exactly why I2's "forever" and this rule do not conflict --
    but the regulation has both, so the code has both."""
    revoked = DAY0
    for days, expect in ((89, Decision.DENY), (91, Decision.ALLOW)):
        at = revoked + timedelta(days=days)
        p = proposal(scheduled_at=at, slots={"solicits_consent": "true"})
        h = history(now=at, opt_out_at=revoked)
        v = decide_to_fixed_point(p, event(), customer(), h, at)
        assert v.decision is expect, f"day {days}: {v.strictest} {v.detail}"


def test_the_rule_that_does_it_is_the_one_we_cite():
    at = DAY0 + timedelta(days=1)
    h = history(now=at, opt_out_at=DAY0)
    v = decide_to_fixed_point(proposal(scheduled_at=at), event(), customer(), h, at)
    assert v.strictest is RuleName.CONSENT_REVOKED_90D
    assert "TCCCPR" in v.citation and "DPDP" in v.citation
    assert v.binds.value == "sender"


def test_a_debit_is_not_a_contact_and_is_not_blocked_by_an_opt_out():
    """A negative test, so I2 cannot pass by denying everything. Opt-out governs
    OUTBOUND CONTACT; it is not a payment freeze, and treating it as one would
    silently destroy the recovery numbers while looking like compliance."""
    from tests.factories import debit_proposal
    at = DAY0 + timedelta(days=1)
    h = history(now=at, opt_out_at=DAY0,
                last_pre_debit_notice_at=DAY0 - timedelta(hours=48))
    p = debit_proposal(scheduled_at=at.replace(hour=14))
    v = decide_to_fixed_point(p, event(), customer(), h, at)
    assert v.decision is Decision.ALLOW
