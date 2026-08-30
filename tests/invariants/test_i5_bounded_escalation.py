"""I5 BOUNDED_ESCALATION.

Per customer: executed contacts <= cap; consecutive contacts >= cooldown apart;
rolling-30-day channel spend <= budget in paise; the ladder
SILENT_RETRY < SMS < WHATSAPP < VOICE < HUMAN_HANDOFF < WRITE_OFF is monotone
non-decreasing and never skips an ENABLED rung; and no VOICE action ever executes.

LLM tokens are tracked separately from channel spend, so the compliance cap is not
entangled with model pricing -- a cheaper model must not buy the right to send more
messages.

Rolling window, never calendar: a calendar reset creates the month-boundary burst the
rule exists to prevent.
"""

from __future__ import annotations

from datetime import timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from src.agent.policy.engine import decide_to_fixed_point
from src.core.config import load_policy
from src.core.enums import (
    CONTACT_ACTIONS,
    ActionType,
    Channel,
    ChannelSeverity,
    Decision,
    RuleName,
)
from src.core.types import Money
from tests.factories import DAY0, contact, customer, event, history, proposal
from tests.invariants.strategies import (
    START,
    contact_proposals,
    contact_records,
    customers,
    events,
)

BUDGET = load_policy()[RuleName.OUTREACH_BUDGET].params
COOLDOWN = timedelta(days=int(load_policy()[RuleName.COOLDOWN_ACTIVE].params["cooldown_days"]))
WINDOW = timedelta(days=int(BUDGET["window_days"]))
DISABLED = set(load_policy()[RuleName.LADDER_MONOTONE].params["disabled_rungs"])


@given(p=contact_proposals,
       prior=st.lists(contact_records, max_size=6),
       cust=customers, ev=events)
@settings(max_examples=500)
def test_frequency_cost_and_ladder_bounds(p, prior, cust, ev):
    """Duplicate events, same-day storms and cross-event-type storms, all at once.
    The quantifier is over what the gate PERMITS."""
    h = history(now=START, contacts=tuple(sorted(prior, key=lambda c: c.at)),
                last_pre_debit_notice_at=START - timedelta(hours=48))
    v = decide_to_fixed_point(p, ev, cust, h, START)
    if not v.permits_action:
        return
    sent = v.effective_proposal
    if sent.action_type not in CONTACT_ACTIONS:
        return

    recent = [c for c in h.contacts if c.at > sent.scheduled_at - WINDOW]
    assert len(recent) < int(BUDGET["max_contacts"]), "contact cap breached"

    cost = int(BUDGET["channel_cost_paise"].get(sent.channel.value, 0))
    spent = sum(int(c.cost_paise) for c in recent)
    assert spent + cost <= int(BUDGET["max_spend_paise"]), "rolling spend budget breached"

    if h.last_contact_at is not None:
        assert sent.scheduled_at - h.last_contact_at >= COOLDOWN, "cooldown breached"

    highest = h.highest_rung
    if highest is not None:
        assert sent.severity_rung >= highest, "the ladder decreased"
        ladder = [r for r in ChannelSeverity if r.name not in DISABLED]
        if sent.severity_rung in ladder and highest in ladder:
            assert ladder.index(sent.severity_rung) <= ladder.index(highest) + 1, \
                "the ladder skipped a rung"


@given(p=contact_proposals, prior=st.lists(contact_records, max_size=6),
       cust=customers, ev=events)
@settings(max_examples=500)
def test_voice_is_never_executed(p, prior, cust, ev):
    """VOICE is present in the enum and disabled in config. It must never come out
    the other side of the gate -- not on the channel, not on the rung."""
    h = history(now=START, contacts=tuple(sorted(prior, key=lambda c: c.at)))
    v = decide_to_fixed_point(p, ev, cust, h, START)
    if not v.permits_action:
        return
    assert v.effective_proposal.channel is not Channel.VOICE
    assert v.effective_proposal.severity_rung is not ChannelSeverity.VOICE


def test_the_cap_is_reached_and_then_holds():
    """A bound that is never approached is not a bound. Walk right up to it."""
    contacts = []
    for i in range(int(BUDGET["max_contacts"])):
        at = DAY0 - timedelta(days=(int(BUDGET["max_contacts"]) - i) * 4)
        contacts.append(contact(at))
        h = history(contacts=tuple(contacts))
        v = decide_to_fixed_point(proposal(), event(), customer(), h, DAY0)
        if len(contacts) < int(BUDGET["max_contacts"]):
            assert v.decision is Decision.ALLOW, f"{len(contacts)} contacts should be fine"
    assert v.decision is Decision.DENY
    assert v.strictest is RuleName.OUTREACH_BUDGET


def test_the_window_is_rolling_so_a_month_boundary_creates_no_burst():
    """Three on the 30th and three more on the 1st is six messages in two days that a
    calendar-windowed cap would call compliant."""
    burst = tuple(contact(DAY0 - timedelta(days=1 + i)) for i in range(3))
    assert decide_to_fixed_point(proposal(), event(), customer(),
                                 history(contacts=burst), DAY0).decision is Decision.DENY


def test_llm_tokens_are_not_part_of_the_channel_budget():
    """The compliance cap counts messages and paise, not tokens. If a cheaper model
    bought the right to send more messages, the cap would be a pricing artefact."""
    assert "token" not in str(BUDGET).lower()
    assert set(BUDGET["channel_cost_paise"]) <= {c.value for c in Channel}


EXEMPT = {ActionType(a) for a in BUDGET.get("exempt_from_count", ())}


def test_every_discretionary_contact_is_blocked_once_the_cap_is_reached():
    contacts = tuple(contact(DAY0 - timedelta(days=4 * (3 - i)),
                             channel=Channel.WHATSAPP, rung=ChannelSeverity.WHATSAPP)
                     for i in range(3))
    h = history(contacts=contacts)
    for action in sorted(CONTACT_ACTIONS, key=lambda a: a.value):
        if action in EXEMPT:
            continue
        for rung in ChannelSeverity:
            p = proposal(action_type=action, severity_rung=rung,
                         channel=Channel.WHATSAPP)
            assert not decide_to_fixed_point(p, event(), customer(), h, DAY0).permits_action


def test_a_mandatory_notice_is_exempt_from_the_COUNT_cap_but_not_from_the_SPEND_cap():
    """`exempt_from_count` is the one loosening in this repo, and it needs its own
    bound or it is a hole. A cl.6(a) pre-transaction notification is not discretionary
    outreach -- refusing to send it means refusing to debit at all -- but it still
    reaches the customer and it still costs money, so the rolling spend budget is
    what stops an unbounded stream of them."""
    assert EXEMPT == {ActionType.SEND_PRE_DEBIT_NOTICE}
    over_count = tuple(contact(DAY0 - timedelta(days=4 * (3 - i)))
                       for i in range(3))
    p = proposal(action_type=ActionType.SEND_PRE_DEBIT_NOTICE)
    assert decide_to_fixed_point(p, event(), customer(),
                                 history(contacts=over_count), DAY0).permits_action

    cost = int(BUDGET["channel_cost_paise"]["sms"])
    n = int(BUDGET["max_spend_paise"]) // cost + 1
    # All INSIDE the rolling window -- spreading them over 60 days would put most of
    # them outside it and the test would pass for the wrong reason.
    over_spend = tuple(contact(DAY0 - timedelta(days=4, hours=i), cost=cost)
                       for i in range(n))
    v = decide_to_fixed_point(p, event(), customer(),
                              history(contacts=over_spend), DAY0)
    assert not v.permits_action and v.strictest is RuleName.OUTREACH_BUDGET


def test_every_workflow_reaches_a_terminal_state_inside_the_horizon():
    """The empirical form, over a real Arm C run rather than over a constructed
    history. Every case old enough to have reached the write-off age either recovered
    or was written off; none is still being worked at the end of the horizon."""
    from src.core.config import cal
    from src.core.enums import Arm, Outcome, RecordType
    from src.harness import arms as arm_registry
    from src.harness.runner import run, world_for

    spec = world_for(7)
    result = run(Arm.C, arm_registry.build(Arm.C), 7, spec=spec,
                 gate=arm_registry.gate_for(Arm.C))
    write_off_days = int(cal("tier0.write_off_after_days"))
    # Three terminal states, all of them absorbing: the money arrived, we wrote it
    # off, or we handed it to a human. HUMAN_HANDOFF counts -- an ambiguous event on
    # a person's desk is finished as far as the agent is concerned, and the rupee
    # value sitting in that bucket is reported rather than hidden.
    TERMINAL_ACTIONS = {ActionType.WRITE_OFF.value, ActionType.HUMAN_HANDOFF.value}
    terminal = {r.event_id for r in result.records
                if (r.record_type is RecordType.OUTCOME
                    and r.payload.get("outcome") == Outcome.RECOVERED.value)
                or (r.record_type is RecordType.EXECUTION
                    and r.payload.get("action_type") in TERMINAL_ACTIONS)}
    open_forever = [c.event.event_id for c in spec.cases
                    if c.day + write_off_days < spec.horizon_days
                    and c.event.event_id not in terminal]
    assert open_forever == [], (
        f"{len(open_forever)} cases never reached a terminal state, e.g. "
        f"{open_forever[:5]}")
