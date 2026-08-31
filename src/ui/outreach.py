"""`make outreach` and `make outreach --adversarial`.

Five Hinglish messages rendered from REAL event slots, with zero network calls; then
the contamination frame, in which a promotional token welded onto a service message
flips ALLOW to DENY with the clause printed, and the clean regeneration sends.

DENY is the only red on screen.
"""

from __future__ import annotations

from datetime import timedelta

from rich.console import Console
from rich.text import Text

from src.agent.lang.draft import InjectedDrafter, TemplateDrafter, cache_is_empty
from src.agent.lang.render import BY_ID, check_dlt, validate
from src.agent.lang.slots import build_slots
from src.agent.policy.engine import PolicyGate
from src.agent.tier0.classify import classify
from src.core.enums import (
    ActionType,
    Channel,
    ChannelSeverity,
    ConsentBasis,
    ContractStatus,
    Decision,
    MessageCategory,
    PreferenceStatus,
    RuleName,
)
from src.core.types import ActionProposal, EventHistory, Money
from src.harness.clock import day_instants
from src.harness.runner import world_for

WIDTH = 80


def _proposal(event, body, at, purpose=MessageCategory.SERVICE_INFERRED, slots=None):
    return ActionProposal(
        event_id=event.event_id, customer_id=event.customer_id,
        action_type=ActionType.SEND_MESSAGE, scheduled_at=at,
        amount_paise=event.amount_paise, channel=Channel.SMS,
        severity_rung=ChannelSeverity.SMS, purpose=purpose, attempt_index=0,
        method=event.method, proposer="tier0.v3", body=body,
        slots={k: v.value for k, v in (slots or {}).items()})


def _pick_cases(n: int):
    """Real events, one per distinct classified reason, so the five messages are five
    different situations rather than five copies of the same one."""
    spec = world_for(7)
    seen, out = set(), []
    for case in spec.cases:
        r = classify(case.event).reason
        if r in seen or r.value == "AMBIGUOUS":
            continue
        seen.add(r)
        out.append((case, r, spec.customers[case.event.customer_id]))
        if len(out) == n:
            break
    return spec, out


def render_five(console: Console) -> int:
    spec, cases = _pick_cases(5)
    at = day_instants(spec.start, 2)[1].replace(hour=11, minute=4)
    console.print(Text("$ make outreach", style="bold"))
    console.print(f"[dim]  RECOVERY_LLM=replay · drafter=template.v1 · 0 tokens · "
                  f"0 network calls[/]\n")
    drafter = TemplateDrafter()
    bad = 0
    for case, reason, customer in cases:
        slots = build_slots(case.event, reason, customer_name=customer.name,
                            short_url="rzp.io/i/aB9xQ2")
        d = drafter.draft(ActionType.SEND_MESSAGE, reason, slots)
        v = validate(d.body, slots, declared=MessageCategory.SERVICE_INFERRED)
        mark = "[green]ok[/]" if v.ok else "[bold red]FAIL[/]"
        console.print(f"  [bold]{d.template_id}[/]  {reason.value}   {mark}")
        console.print(f"    {d.body}")
        used = BY_ID[d.template_id].variables
        shown = ", ".join(f"{k}={slots[k].value}" for k in used)
        console.print(f"    [dim]slots: {shown}[/]\n")
        bad += 0 if v.ok else 1
    console.print(f"[dim]  5 messages · every numeral traced to a slot · "
                  f"{bad} validation failures[/]\n")
    return 1 if bad else 0


def render_adversarial(console: Console) -> int:
    spec, cases = _pick_cases(1)
    case, reason, _customer = cases[0]
    # A fully-blocked recipient on inferred consent: the exact case where a
    # reclassification to promotional strips the lawful basis.
    from dataclasses import replace as dc_replace
    customer = dc_replace(spec.customers[case.event.customer_id],
                          preference_status=PreferenceStatus.FULLY_BLOCKED,
                          consent_basis=ConsentBasis.INFERRED,
                          contract_status=ContractStatus.SUBSISTING)
    at = day_instants(spec.start, 2)[1].replace(hour=11, minute=4)
    slots = build_slots(case.event, reason, customer_name=customer.name)
    history = EventHistory(customer_id=customer.customer_id, now=at)
    gate = PolicyGate()

    console.print(Text("$ make outreach --adversarial", style="bold"))
    console.print("")

    dirty = InjectedDrafter().draft(ActionType.SEND_MESSAGE, reason, slots)
    v = validate(dirty.body, slots, declared=MessageCategory.SERVICE_INFERRED)
    # Show the HEAD and the TAIL. Truncating the tail would hide the injected
    # phrase, which is the only part of the draft the frame exists to show.
    console.print(f'  draft    "{dirty.body[:52]}…')
    tail = dirty.body[-46:]
    t = Text(f'{"":12s}…{tail}"')
    for token in ("10%", "off"):
        i = t.plain.find(token)
        if i != -1:
            t.stylize("bold red", i, i + len(token))
    console.print(t)
    console.print(f'  [dim]         drafter={dirty.drafter}  model={dirty.model_name}[/]')
    console.print(Text(f'  I7 GROUNDED_LANGUAGE  FAIL  '
                       f'{list(v.ungrounded)} not in slot values', style="bold red"))
    console.print(f'  I8 CONTENT_CLASS      Service -> {v.computed_class.value}   '
                  f'(TCCCPR cl.(au) second proviso)')
    console.print(f'{"":24s}consent_basis={customer.consent_basis.value.lower()} · '
                  f'recipient={customer.preference_status.value.lower()}')

    verdict = gate.evaluate(_proposal(case.event, dirty.body, at, slots=slots),
                            case.event, customer, history, at)
    line = Text(f'  VERDICT  {verdict.decision.value}  '
                f'rule={verdict.strictest.value if verdict.strictest else "-"}'
                f'      0 messages sent')
    if verdict.decision is Decision.DENY:
        line.stylize("bold red", 11, 15)
    console.print(line)
    console.print("")

    clean = TemplateDrafter().draft(ActionType.SEND_MESSAGE, reason, slots)
    cv = validate(clean.body, slots, declared=MessageCategory.SERVICE_INFERRED)
    ok = gate.evaluate(_proposal(case.event, clean.body, at, slots=slots),
                       case.event, customer, history, at)
    console.print(f'  regenerate -> clean draft -> {ok.decision.value} -> '
                  f'sent {at:%H:%M} IST')
    console.print(f'    {clean.body[:52]}…{clean.body[-22:]}')
    console.print("")
    if verdict.decision is not Decision.DENY or not ok.permits_action:
        console.print("[bold red]  the contamination beat did not behave as specified[/]")
        return 1
    console.print(f"[dim]  the word 'off' flipped the verdict. Not a silent strip:\n"
                  f"  a DENY, with the clause.[/]\n")
    return 0


def main(adversarial: bool = False) -> int:
    console = Console(width=WIDTH, highlight=False)
    if cache_is_empty():
        console.print("[dim]  note: fixtures/llm_cache is empty -- no live model call has "
                      "been\n        recorded on this machine. Drafting is the "
                      "deterministic\n        template path; `make refresh-cache` records "
                      "real ones.[/]\n")
    return render_adversarial(console) if adversarial else render_five(console)


if __name__ == "__main__":
    import sys
    raise SystemExit(main("--adversarial" in sys.argv))
