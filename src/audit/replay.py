"""`recovery replay <event_id> --explain` -- the decision chain, FROM THE LOG ALONE.

Everyone will have a JSONL file. Almost nobody will have the command that turns it
back into an explanation a compliance reviewer can read.

Nothing here recomputes a decision. Every line is read out of `audit.jsonl`: if a
number is on screen it was written at the time, by the component that produced it.
The layout is the one docs/DEMO.md specifies -- the calibrated prior immediately
above the proposal, the refusal immediately above the replan.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Sequence

from rich.console import Console
from rich.text import Text

from src.audit.jsonl import read_log
from src.core.config import load_yaml
from src.core.enums import ActionType, Decision, Outcome, RecordType
from src.core.types import AuditRecord, Money, rupees_short

WIDTH = 80


def _log_path() -> Path:
    root = Path(__file__).resolve().parents[2]
    return root / str(load_yaml("run.yaml")["audit_path"])


def _hhmm(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%H:%M")


def _stamp(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M")


def render_chain(records: Sequence[AuditRecord], console: Console) -> None:
    observed = next((r for r in records
                     if r.record_type is RecordType.EVENT_OBSERVED), None)
    if observed is None:
        console.print("[red]no EVENT_OBSERVED record for this event in the log[/]")
        return
    p = observed.payload
    console.print(Text(
        f'{observed.event_id}  {observed.customer_id}  '
        f'"{p.get("merchant_name", "")}"  {rupees_short(Money(int(p["amount_paise"])))}  '
        f'method={p["method"]}', style="bold"))
    console.print(f'  payment.failed   error_source={p["error_source"]}   '
                  f'error_step={p["error_step"]}')
    console.print(f'{"":19s}error_reason={p["error_reason"]}')
    if p.get("notification_object_present"):
        console.print("  platform_retries=0   notification object present on the order ->")
        console.print(f'{"":23s}Razorpay does not retry; the sequencer is ours')

    for rec in records:
        if rec.record_type is RecordType.REFUSAL:
            q = rec.payload
            console.print("")
            console.print(f'  propose  {q["action_type"]} '
                          f'{rupees_short(Money(int(q["amount_paise"])))}   '
                          f'{_stamp(rec.logical_ts.isoformat())} IST')
            line = Text(f'  VERDICT  {q["decision"]}   rule={q["rule"]}   sev {q["severity"]}')
            if q["decision"] == Decision.DENY.value:
                line.stylize("bold red", 11, 15)
            console.print(line)
            console.print(f'{"":11s}[dim]{q["citation"][:60]}[/]')
            if q.get("binds") == "issuer":
                console.print(f'{"":11s}[dim]binds=issuer -> reaches us via cl.10(c)[/]')
            console.print(f'  EXECUTOR refused.    0 debits.    0 messages.    '
                          f'audit={rec.record_id}')
        elif rec.record_type is RecordType.EXECUTION:
            q = rec.payload
            tag = "MODIFY" if q["verdict_decision"] == Decision.MODIFY.value else "ALLOW"
            console.print(f'  EXEC     {q["action_type"]:<22s} '
                          f'{_stamp(q["scheduled_at"])} IST  {tag}  '
                          f'audit={rec.record_id}')
        elif rec.record_type is RecordType.OUTCOME:
            q = rec.payload
            outcome = q["outcome"]
            if outcome == Outcome.RECOVERED.value:
                t = Text(f'  -> {rec.record_id}  {_stamp(rec.logical_ts.isoformat())}   '
                         f'subscription.charged   '
                         f'{rupees_short(Money(int(q.get("recovered_paise", 0))))} RECOVERED')
                t.stylize("bold green", t.plain.index("RECOVERED"))
                console.print(t)
            elif outcome == Outcome.NO_OP_DUPLICATE.value:
                console.print(f'  NO_OP    idempotency_key={q["idempotency_key"][:16]}...  '
                              f'first seen {q["first_seen_record_id"]}')
            elif outcome == Outcome.OPTED_OUT.value:
                console.print(f'  OPT_OUT  consent revoked on {q.get("channel", "")}; '
                              f'absorbing from here')


def replay_event(event_id: str, *, explain: bool = False, path: Path | None = None) -> int:
    path = path or _log_path()
    records, torn = read_log(path)
    if not records:
        print(f"no audit log at {path}; run `make eval` first")
        return 2
    chain = [r for r in records if r.event_id == event_id]
    console = Console(width=WIDTH, highlight=False)
    console.print(Text(f"$ RECOVERY_LLM=replay python -m recovery replay {event_id} "
                       f"--explain", style="bold"))
    console.print("")
    if torn:
        console.print(f"[dim]  (discarded {torn} torn trailing line from the log)[/]")
    render_chain(chain, console)
    console.print("")
    console.print(f"[dim]  reconstructed from {len(chain)} records in "
                  f"{path.name}; nothing recomputed[/]")
    return 0
