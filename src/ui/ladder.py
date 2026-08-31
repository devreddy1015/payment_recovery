"""`recovery demo-ladder` -- one customer walking up the intrusiveness ladder, and
being stopped at every rung that is closed to her.

Demos are built to show things working. This is the most legible way to show a system
refusing to work, which is the harder and more useful thing to demonstrate: the rung
VOICE is structurally disabled, the rung above it is gated on monotone escalation, the
budget closes the whole ladder, and a promise-to-pay silences everything for three days.
"""

from __future__ import annotations

from datetime import timedelta

from rich.console import Console
from rich.text import Text

from src.agent.policy.engine import PolicyGate
from src.core.config import cal, load_policy
from src.core.enums import (
    ActionType,
    Channel,
    ChannelSeverity,
    Decision,
    Intent,
    MessageCategory,
    RuleName,
)
from src.core.types import (
    ActionProposal,
    ContactRecord,
    EventHistory,
    Money,
    PromiseToPay,
    rupees_short,
)
from src.harness.runner import world_for

WIDTH = 80

RUNGS = (
    (ChannelSeverity.SILENT_RETRY, Channel.NONE, ActionType.RETRY_DEBIT),
    (ChannelSeverity.SMS, Channel.SMS, ActionType.SEND_MESSAGE),
    (ChannelSeverity.WHATSAPP, Channel.WHATSAPP, ActionType.SEND_MESSAGE),
    (ChannelSeverity.VOICE, Channel.VOICE, ActionType.SEND_MESSAGE),
    (ChannelSeverity.HUMAN_HANDOFF, Channel.HUMAN, ActionType.HUMAN_HANDOFF),
    (ChannelSeverity.WRITE_OFF, Channel.NONE, ActionType.WRITE_OFF),
)


def _proposal(event, rung, channel, action, at, idx):
    return ActionProposal(
        event_id=event.event_id, customer_id=event.customer_id, action_type=action,
        scheduled_at=at, amount_paise=event.amount_paise, channel=channel,
        severity_rung=rung, purpose=MessageCategory.SERVICE_INFERRED,
        attempt_index=idx, method=event.method, proposer="tier0.v3",
        body=f"Namaste, {event.merchant_name} ka payment "
             f"{rupees_short(Money(int(event.amount_paise)))} pending hai. "
             f"Reply STOP to opt out.",
        slots={"merchant": event.merchant_name,
               "amount": rupees_short(Money(int(event.amount_paise)))})


def _line(console, rung, verdict, note=""):
    bar = "|" * (int(rung) + 1)
    decision = verdict.decision.value
    t = Text(f"  {bar:<7s} {rung.name:<14s} {decision:<7s} ")
    if verdict.decision is Decision.DENY:
        t.stylize("bold red", 23, 30)
    elif verdict.decision is Decision.ALLOW:
        t.stylize("green", 23, 30)
    rule = verdict.strictest.value if verdict.strictest else ""
    t.append(f"{rule}")
    console.print(t)
    if verdict.detail:
        console.print(f'{"":31s}[dim]{verdict.detail[:44]}[/]')
    if note:
        console.print(f'{"":31s}[dim]{note}[/]')


def main(console: Console | None = None) -> int:
    # Injectable so `make walkthrough` can capture this frame at a known width
    # with rich's colour intact, and so a test can diff it against the committed
    # page. A renderer that owns its own console can only be checked by eye.
    console = console or Console(width=WIDTH, highlight=False)
    spec = world_for(7)
    case = spec.cases[0]
    event = case.event
    customer = spec.customers[event.customer_id]
    gate = PolicyGate()
    start = event.occurred_at.replace(hour=11, minute=0)

    console.print(Text("$ recovery demo-ladder", style="bold"))
    console.print(f"  {event.event_id}  {customer.customer_id}  "
                  f'"{event.merchant_name}"  '
                  f"{rupees_short(Money(int(event.amount_paise)))}\n")
    console.print("  [dim]rung            verdict  rule[/]")

    contacts: list[ContactRecord] = []
    at = start
    for i, (rung, channel, action) in enumerate(RUNGS):
        history = EventHistory(customer_id=customer.customer_id, now=at,
                               contacts=tuple(contacts),
                               last_pre_debit_notice_at=start - timedelta(hours=48))
        v = gate.evaluate(_proposal(event, rung, channel, action, at, i),
                          event, customer, history, at)
        note = ""
        if rung is ChannelSeverity.VOICE:
            note = "channel disabled by config; never executes"
        _line(console, rung, v, note)
        if v.permits_action and action in (ActionType.SEND_MESSAGE,):
            eff = v.effective_proposal
            contacts.append(ContactRecord(
                at=eff.scheduled_at, event_id=event.event_id, channel=eff.channel,
                severity_rung=eff.severity_rung, action_type=eff.action_type,
                category=eff.purpose,
                cost_paise=Money(int(load_policy()[RuleName.OUTREACH_BUDGET]
                                     .params["channel_cost_paise"]
                                     .get(eff.channel.value, 0)))))
            at = at + timedelta(days=int(cal("tier0.escalate_after_days")))

    # And then she names a date, and the system does nothing at all.
    console.print("")
    # "parso" is two days. The promise date must match the text it came from, or
    # the demo is showing a date the parser did not produce.
    promised = at + timedelta(days=2)
    history = EventHistory(
        customer_id=customer.customer_id, now=at, contacts=(),
        promise=PromiseToPay(event_id=event.event_id, customer_id=customer.customer_id,
                             intent=Intent.PROMISE, raw_text="parso pay kar dunga",
                             message_at=at, promised_at=promised, resolver="'parso'"))
    console.print('  she replies  "parso pay kar dunga"')
    for offset in (0, 2, 4):
        when = at + timedelta(days=offset)
        v = gate.evaluate(_proposal(event, ChannelSeverity.SMS, Channel.SMS,
                                    ActionType.SEND_MESSAGE, when, 9),
                          event, customer,
                          EventHistory(customer_id=customer.customer_id, now=when,
                                       promise=history.promise), when)
        t = Text(f"  day +{offset}   SEND_MESSAGE   {v.decision.value:<7s} "
                 f"{v.strictest.value if v.strictest else ''}")
        if v.decision is Decision.DENY:
            t.stylize("bold red", 27, 34)
        console.print(t)
    console.print(f'{"":10s}[dim]when she names a date, the system does nothing at all\n'
                  f'{"":10s}for three days. That is the feature.[/]\n')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
