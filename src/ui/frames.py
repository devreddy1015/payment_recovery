"""The protected frame. 80 columns, 30 rows, one keystroke.

DENY is the only red on screen. RECOVERED is the only green. Everything else is
plain. This is the hook: the gate working, not a diagram.

Zero LLM calls in this frame by design, so it survives every cut on the cut list.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from rich.console import Console
from rich.text import Text

from src.core.types import Money, rupees_short

WIDTH = 80
HEIGHT = 30


def _ts(iso: str) -> str:
    return iso.replace("T", " ")[:16]


def render_cold_open(d: Mapping[str, Any], console: Console | None = None) -> list[str]:
    """Build the frame as lines so its geometry can be ASSERTED by a test."""
    L: list[str] = []
    add = L.append
    amt = rupees_short(Money(d["amount_paise"]))

    add(f'{d["event_id"]}  {d["customer_id"]}  {d["subscription_id"]}  '
        f'"{d["customer_name"]}"  {amt}  method={d["method"]}')
    w = d["webhook"]
    add(f'  payment.failed   error_source={w["error_source"]}   error_step={w["error_step"]}')
    add(f'                   error_reason={w["error_reason"]}')
    add(f'  platform_retries={w["platform_retries"]}   notification object present on the order ->')
    add( '                       Razorpay does not retry; the sequencer is ours')
    add(f'  tier0    {d["tier0"]["reason"]:<22s} {d["tier0"]["how"]}')
    p = d["prior"]
    add(f'  prior    p(recover | retry today) = {p["p_recover_if_retry_today"]:.2f}   '
        f'{p["source_ref"]}  [source: url]')
    pr = d["proposal"]
    add(f'  propose  {pr["action_type"]} {rupees_short(Money(pr["amount_paise"]))}   '
        f'today {_ts(pr["scheduled_at"])[-5:]} IST      proposer={pr["proposer"]}')
    add("")
    pol = d["policy"]
    add(f'  policy   {pol["rules_evaluated"]} rules evaluated, {len(pol["fired"])} fired:')
    for f in pol["fired"]:
        add(f'    {f["rule"]:<29s} {f["decision"]:<7s} sev {f["severity"]:<3d} {f["detail"]}')
        add(f'{"":34s}{f["citation"]}')
        if f.get("binds_note"):
            add(f'{"":34s}{f["binds_note"]}')
    add(f'  VERDICT  {pol["verdict"]}   rule={pol["strictest"]}   '
        f'(strictest of {len(pol["fired"])})')
    ex = d["executor"]
    add(f'  EXECUTOR refused.    {ex["debits"]} debits.    {ex["messages"]} messages.    '
        f'audit={ex["audit_record"]}')
    add("")
    rp = d["replan"]
    add(f'  REPLAN   {rp[0]["action"]}  {_ts(rp[0]["at"])[-5:]}  {rp[0]["note"]}')
    add(f'           {rp[1]["action"]} {rupees_short(Money(rp[1]["amount_paise"]))}   '
        f'{_ts(rp[1]["at"])} IST  {rp[1]["note"]}')
    r = d["resolution"]
    add(f'  -> {r["audit_record"]}  {_ts(r["at"])}   {r["event"]}   '
        f'{rupees_short(Money(r["amount_paise"]))} {r["outcome"]}')
    return L


def print_cold_open(fixture: Path, console: Console | None = None) -> int:
    # Injectable so `make walkthrough` can capture this frame at a known width
    # with rich's colour intact, and so a test can diff it against the committed
    # page. A renderer that owns its own console can only be checked by eye.
    d = json.loads(fixture.read_text(encoding="utf-8"))
    lines = render_cold_open(d)
    console = console or Console(width=WIDTH, highlight=False)

    console.print(Text("$ RECOVERY_LLM=replay python -m recovery replay "
                       f'{d["event_id"]} --explain', style="bold"))
    console.print("")
    for ln in lines:
        t = Text(ln)
        # DENY is the only red. RECOVERED is the only green.
        for token, style in (("DENY", "bold red"), ("RECOVERED", "bold green")):
            idx = ln.find(token)
            while idx != -1:
                t.stylize(style, idx, idx + len(token))
                idx = ln.find(token, idx + 1)
        console.print(t)

    over = [(i, len(x)) for i, x in enumerate(lines) if len(x) > WIDTH]
    used = len(lines) + 2
    console.print("")
    console.print(
        f"[dim]frame: {used}/{HEIGHT} rows, max col "
        f"{max((len(x) for x in lines), default=0)}/{WIDTH}"
        f"{'  OVERFLOW ' + str(over) if over else '  fits'}[/]"
    )
    return 1 if over or used > HEIGHT else 0
