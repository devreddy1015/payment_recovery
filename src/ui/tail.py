"""`recovery tail` -- audit.jsonl as one coloured line per record, for a second pane.

The two-pane shot is the point: `replay` on the left turning the log into an
explanation, `tail` on the right showing the log it is reading. It makes "there is
exactly one source of state" a thing you can see rather than a thing you are told.
"""

from __future__ import annotations

import time
from pathlib import Path

from rich.console import Console

from src.audit.jsonl import from_json
from src.core.enums import Decision, Outcome, RecordType

STYLE = {
    RecordType.EVENT_OBSERVED: "dim",
    RecordType.PROPOSAL: "cyan",
    RecordType.VERDICT: "yellow",
    RecordType.EXECUTION: "white",
    RecordType.OUTCOME: "green",
    RecordType.REFUSAL: "bold red",
    RecordType.CRASH_MARKER: "bold magenta",
}


def line(rec) -> tuple[str, str]:
    p = rec.payload
    bits = [f"{rec.record_id}", f"{rec.arm.value}", f"{rec.record_type.value:<14s}",
            f"{rec.event_id:<12s}", f"{rec.customer_id:<11s}"]
    if rec.record_type is RecordType.REFUSAL:
        bits.append(f'{p.get("decision", "")} {p.get("rule", "")}')
    elif rec.record_type is RecordType.EXECUTION:
        bits.append(f'{p.get("action_type", "")} {p.get("channel", "")}')
    elif rec.record_type is RecordType.OUTCOME:
        bits.append(str(p.get("outcome", "")))
    else:
        bits.append(str(p.get("kind", p.get("method", ""))))
    style = STYLE.get(rec.record_type, "")
    if rec.record_type is RecordType.OUTCOME \
            and p.get("outcome") == Outcome.NO_OP_DUPLICATE.value:
        style = "magenta"
    return " ".join(bits), style


def tail(path: Path, *, follow: bool = False, limit: int = 40) -> int:
    console = Console(highlight=False)
    if not path.exists():
        console.print(f"[red]no audit log at {path}; run `make eval` first[/]")
        return 2
    with path.open("r", encoding="utf-8") as fh:
        rows = fh.readlines()
    for raw in rows[-limit:]:
        try:
            text, style = line(from_json(raw))
        except Exception:                                    # torn trailing line
            continue
        console.print(text, style=style)
    if not follow:
        return 0
    with path.open("r", encoding="utf-8") as fh:
        fh.seek(0, 2)
        while True:
            raw = fh.readline()
            if not raw:
                time.sleep(0.2)
                continue
            try:
                text, style = line(from_json(raw))
            except Exception:
                continue
            console.print(text, style=style)
