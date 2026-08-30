"""`recovery try --event <file|->` -- one real webhook in, the whole chain out.

`recovery explain` takes a *proposal*: whoever runs it has already picked the action,
the attempt index and the pre-debit notice time, which is the agent's job. That makes
it a fine frame for the policy ladder and a useless one for "here is my payload, what
would you do". This command starts one step earlier, at the bytes Razorpay actually
POSTs, and prints every stage between them:

    ingest -> classify -> propose -> policy -> executor -> rendered message

Two honesties are load-bearing and both are printed on the frame rather than buried
in this docstring:

* **A webhook does not carry consent, preference, or our own history.** Those are
  assumed, the assumption is printed, and `--context` replaces it. Nothing is guessed
  silently.
* **The port is a dry run.** Nothing leaves the machine, and the frame says so. This
  command tells you what the system DECIDES and EXECUTES; it does not and cannot tell
  you whether the customer pays. That number only exists against a counterfactual,
  which is what `make eval` is for.

`now` defaults to the webhook's own `created_at`, so a case file is reproducible
forever: no wall clock enters this command, which is also what keeps it inside the
"no `datetime.now()` outside `src/harness/`" rule.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from rich.console import Console
from rich.text import Text

from src.agent.exec.executor import Executor, channel_costs
from src.agent.lang.draft import cache_is_empty
from src.agent.lang.render import validate
from src.agent.lang.slots import Slot
from src.agent.policy.engine import PolicyGate
from src.agent.tier0.classify import VERSION as TIER0_VERSION, classify
from src.agent.tier0.propose import propose
from src.audit.ingest import IngestError, parse_payment_failed
from src.audit.sink import MemorySink
from src.audit.webhook import verify
from src.core.enums import (
    ActionType,
    Arm,
    Channel,
    ChannelSeverity,
    ConsentBasis,
    ContractStatus,
    Intent,
    MessageCategory,
    Outcome,
    PaymentMethod,
    PreferenceStatus,
    RecordType,
)
from src.core.types import (
    ActionResult,
    ContactRecord,
    Customer,
    DebitRecord,
    DowntimeWindow,
    EventHistory,
    EventId,
    FailureEvent,
    Money,
    PromiseToPay,
    RunId,
    ensure_ist,
    rupees_short,
)
from src.ui.explain import WIDTH, render_header, render_policy

#: The neutral default. Every field is the WEAKEST position that still permits
#: contact, so a case file that says nothing gets the most permissive lawful context
#: and any DENY the frame prints is one the payload itself earned.
DEFAULT_CUSTOMER = dict(
    name="", consent_basis="INFERRED", preference_status="UNREGISTERED",
    contract_status="SUBSISTING", is_regulated_lender_customer=False,
)


class DryRunPort:
    """Stands where the rail would be. Records what reached it and sends nothing.

    A demo command that quietly held a live credential would be the single worst
    thing in this repo, so there is no code path here that could acquire one.
    """

    def __init__(self) -> None:
        self.performed: list[Any] = []

    def perform(self, action) -> ActionResult:
        self.performed.append(action)
        return ActionResult(delivered=True, detail="dry run -- nothing left this machine")


def _dt(raw: str | None) -> datetime | None:
    return ensure_ist(datetime.fromisoformat(raw)) if raw else None


def _customer(event: FailureEvent, ctx: Mapping[str, Any]) -> tuple[Customer, bool]:
    c = {**DEFAULT_CUSTOMER, **(ctx.get("customer") or {})}
    supplied = bool(ctx.get("customer"))
    return Customer(
        customer_id=event.customer_id,
        name=c["name"] or event.merchant_name or "customer",
        consent_basis=ConsentBasis(c["consent_basis"]),
        preference_status=PreferenceStatus(c["preference_status"]),
        contract_status=ContractStatus(c["contract_status"]),
        is_regulated_lender_customer=bool(c["is_regulated_lender_customer"]),
        consent_revoked_at=_dt(c.get("consent_revoked_at")),
        dispute_open=bool(c.get("dispute_open", False)),
    ), supplied


def _history(event: FailureEvent, ctx: Mapping[str, Any], now: datetime) -> EventHistory:
    h = ctx.get("history") or {}
    costs = channel_costs()
    contacts = tuple(
        ContactRecord(
            at=ensure_ist(datetime.fromisoformat(c["at"])),
            event_id=EventId(c.get("event_id", event.event_id)),
            channel=Channel(c.get("channel", "sms")),
            severity_rung=ChannelSeverity[c.get("severity_rung", "SMS")],
            action_type=ActionType(c.get("action_type", "SEND_MESSAGE")),
            category=MessageCategory(c.get("category", "SERVICE_INFERRED")),
            cost_paise=Money(int(c.get("cost_paise",
                                       costs.get(c.get("channel", "sms"), 0)))),
        ) for c in h.get("contacts", []))
    debits = tuple(
        DebitRecord(
            at=ensure_ist(datetime.fromisoformat(d["at"])),
            event_id=EventId(d.get("event_id", event.event_id)),
            amount_paise=Money(int(d.get("amount_paise", event.amount_paise))),
            attempt_index=int(d.get("attempt_index", 0)),
            outcome=Outcome(d.get("outcome", "FAILED")),
        ) for d in h.get("debits", []))
    promise = None
    if p := h.get("promise"):
        promise = PromiseToPay(
            event_id=EventId(p.get("event_id", event.event_id)),
            customer_id=event.customer_id, intent=Intent(p.get("intent", "PROMISE")),
            raw_text=p.get("raw_text", ""),
            message_at=ensure_ist(datetime.fromisoformat(p["message_at"])),
            promised_at=_dt(p.get("promised_at")),
            confidence=float(p.get("confidence", 0.0)),
            resolver=p.get("resolver", "context-file"))
    downtimes = tuple(
        DowntimeWindow(
            downtime_id=d.get("downtime_id", "dt_ctx"),
            method=PaymentMethod(d.get("method", event.method.value)),
            severity=d.get("severity", "high"), status=d.get("status", "started"),
            instrument=dict(d.get("instrument", {})),
            started_at=ensure_ist(datetime.fromisoformat(d["started_at"])),
            resolved_at=_dt(d.get("resolved_at")))
        for d in h.get("downtimes", []))
    return EventHistory(
        customer_id=event.customer_id, now=now, contacts=contacts, debits=debits,
        opt_out_at=_dt(h.get("opt_out_at")),
        dispute_open=bool(h.get("dispute_open", False)),
        last_pre_debit_notice_at=_dt(h.get("last_pre_debit_notice_at")),
        promise=promise, downtimes=downtimes,
        last_transaction_at=_dt(h.get("last_transaction_at")))


def _short(path: Path) -> str:
    """The echoed command line is part of the frame, so an absolute path handed in by
    a test or a shell completion must not blow the 80 columns open."""
    try:
        rel = os.path.relpath(path, Path.cwd())
    except ValueError:                                      # different drive
        return path.name
    return rel if len(rel) <= len(str(path)) else str(path)


def _read(path: Path | None) -> bytes:
    """`-` is stdin, because the natural way to reach for this is a pipe."""
    if path is None or str(path) == "-":
        return sys.stdin.buffer.read()
    return path.read_bytes()


def _signature_line(raw: bytes, signature: str | None) -> str:
    if not signature:
        return "not checked -- pass --signature to verify"
    secret = os.environ.get("RAZORPAY_WEBHOOK_SECRET")
    if not secret:
        return "--signature given but RAZORPAY_WEBHOOK_SECRET is unset"
    v = verify(raw, signature, [("current", secret.encode())])
    return ("OK -- " + v.detail) if v.ok else ("REJECTED -- " + v.detail)


def try_event(path: Path | None, *, context: Path | None = None,
              now_raw: str | None = None, signature: str | None = None,
              console: Console | None = None) -> int:
    # The console is injectable for exactly one reason: a width test that renders at
    # 80 columns can never fail, because rich has already wrapped everything to 80.
    # `tests/unit/test_try_frame.py` renders at 200 and asserts 80, which is the only
    # arrangement in which "the frame fits" is a claim rather than a tautology.
    console = console or Console(width=WIDTH, highlight=False)
    raw = _read(path)
    try:
        event = parse_payment_failed(raw)
    except IngestError as exc:
        console.print(f"[bold red]INGEST FAILED[/]  {exc}")
        return 2

    ctx: Mapping[str, Any] = json.loads(context.read_text("utf-8")) if context else {}
    now = ensure_ist(datetime.fromisoformat(now_raw)) if now_raw else (
        _dt(ctx.get("now")) or event.occurred_at)
    customer, ctx_customer = _customer(event, ctx)
    history = _history(event, ctx, now)

    src = "-" if path is None or str(path) == "-" else _short(path)
    console.print(Text(f"$ recovery try --event {src}", style="bold"))
    console.print("")

    console.print(f"  [bold]INGEST[/]     payment.failed  {event.payment_id or '-'}  "
                  f"{rupees_short(event.amount_paise)}")
    console.print(f"             signature   {_signature_line(raw, signature)}")
    console.print(f"             rail        {event.method.value}  "
                  f"surface={event.surface.value}")
    flat = (f"{event.error_code or '-'} / {event.error_source} / "
            f"{event.error_step} / {event.error_reason}")
    for i, chunk in enumerate(_wrap(flat, width=54)):
        console.print(f"             {'error  ' if i == 0 else '       '}     {chunk}")
    console.print("")

    console.print("  [bold]ASSUMED[/]    a webhook carries none of this; "
                  "--context replaces it")
    console.print(f"             consent={customer.consent_basis.value}  "
                  f"preference={customer.preference_status.value}"
                  f"{'' if ctx_customer else '   [dim](default)[/]'}")
    console.print(f"             contract={customer.contract_status.value}  "
                  f"lender={str(customer.is_regulated_lender_customer).lower()}"
                  f"   [dim]gates the 08:00-19:00 window[/]")
    notice = (f"{history.last_pre_debit_notice_at:%d %b %H:%M}"
              if history.last_pre_debit_notice_at else "none")
    console.print(f"             history     {len(history.contacts)} contacts, "
                  f"{len(history.debits)} debits, pre-debit notice: {notice}")
    console.print(f"             now         {now:%Y-%m-%d %H:%M} IST"
                  f"{'' if now_raw or ctx.get('now') else '  [dim](the webhook created_at)[/]'}")
    console.print("")

    cl = classify(event)
    console.print(f"  [bold]CLASSIFY[/]   {TIER0_VERSION}  [bold]{cl.reason.value}[/]")
    console.print("             keyed on the 4-tuple, never the reason alone:")
    for chunk in _wrap(" / ".join(cl.key), width=62):
        console.print(f"             [dim]{chunk}[/]")
    if cl.vendor_says_unknown:
        console.print("             [dim]Razorpay documents this reason as one it "
                      "may not know[/]")
    if cl.out_of_enum_source:
        console.print(f"             [dim]error_source {event.error_source!r} is "
                      f"out-of-enum and was tolerated[/]")
    console.print("")

    proposals = propose(cl, event, customer, history, now)
    console.print(f"  [bold]PROPOSE[/]    {len(proposals)} proposal"
                  f"{'' if len(proposals) == 1 else 's'}")
    console.print("")

    sink, port = MemorySink(), DryRunPort()
    executor = Executor(sink=sink, port=port, run_id=RunId("run_try"), arm=Arm.C)
    gate = PolicyGate()

    render_header(event, console)
    executed = 0
    for proposal in proposals:
        verdict = gate.evaluate(proposal, event, customer, history, now)
        render_policy(verdict, proposal, console)
        action = executor.execute(verdict, now=now)
        if action is None:
            continue
        executed += 1
        eff = verdict.effective_proposal
        console.print(f"  [bold green]EXECUTOR[/] {action.action_type.value}  "
                      f"channel={action.channel.value}  "
                      f"rung={action.severity_rung.name}")
        if eff.body:
            for line in _wrap(eff.body):
                console.print(f"    [dim]{line}[/]")
            # Re-checked HERE, on the body that actually EXECUTED, and from the slot
            # values as the audit record carries them -- not from the draft the
            # proposer held. Validating one string and executing another is the whole
            # gap I7 exists to close, so the check has to sit on this side of the gate.
            v = validate(eff.body, _slots_from_record(eff.slots),
                         declared=eff.purpose)
            drift = ("" if v.computed_class is eff.purpose
                     else f" -> {v.computed_class.value}")
            console.print(f"    I7 {'ok' if v.i7_ok else '[bold red]FAIL[/]'}   "
                          f"I8 {eff.purpose.value}{drift}")
            if not v.ok:
                console.print(f"    [bold red]{v.detail}[/]")
        console.print("")

    refusals = sum(1 for r in sink.records() if r.record_type is RecordType.REFUSAL)
    debits = sum(1 for a in port.performed if a.action_type is ActionType.RETRY_DEBIT)
    msgs = sum(1 for a in port.performed if a.channel is not Channel.NONE)
    console.print(f"  [bold]SUMMARY[/]    {executed} executed, {refusals} refused, "
                  f"{debits} debit(s), {msgs} message(s)")
    console.print(f"             {len(sink.records())} audit records, in memory only")
    console.print("             [dim]dry-run port: nothing left this machine. This "
                  "frame shows what[/]")
    console.print("             [dim]the system decides, never whether the customer "
                  "pays -- that[/]")
    console.print("             [dim]number needs a counterfactual, which is "
                  "`make eval`.[/]")
    if cache_is_empty():
        console.print("             [dim]fixtures/llm_cache is empty; drafting is the "
                      "template path.[/]")
    return 0


def _slots_from_record(values: Mapping[str, str]) -> dict[str, Slot]:
    """The audit record stores slot VALUES, not `Slot` objects -- that is what makes
    I7 checkable from the log alone, months later, with nothing re-rendered. Rebuild
    the shape `validate` wants and say plainly where it came from."""
    return {k: Slot(k, v, "audit.record", "recorded") for k, v in (values or {}).items()}


def _wrap(body: str, width: int = 72) -> list[str]:
    out, line = [], ""
    for word in body.split():
        if len(line) + len(word) + 1 > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        out.append(line)
    return out

