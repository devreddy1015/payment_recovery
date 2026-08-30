"""`recovery run --arm C --seed 7` -- one arm, one seed, into a durable audit.jsonl.

This is what the two-pane demo reads: `recovery replay` on the left and
`recovery tail` on the right, both looking at the same file, because there is exactly
one source of state.
"""

from __future__ import annotations

from pathlib import Path

from rich.console import Console

from src.audit.jsonl import JsonlSink
from src.audit.replay import _log_path
from src.core.enums import Arm, Outcome, RecordType
from src.core.types import Money, rupees_short
from src.harness import arms as arm_registry
from src.harness.runner import run, world_for


def run_one(arm_name: str, seed: int, path: Path | None = None) -> int:
    arm = Arm[arm_name.strip().upper().replace("'", "_PRIME")]
    path = path or _log_path()
    console = Console(highlight=False)
    with JsonlSink(path) as sink:
        result = run(arm, arm_registry.build(arm), seed, spec=world_for(seed), sink=sink)
    m = result.metrics.pooled
    console.print(
        f"\n  arm [bold]{arm.value}[/]  seed {seed}  run_id {result.run_id}\n"
        f"  {m.events} events  {m.recovered_count} recovered  "
        f"{rupees_short(Money(m.recovered_paise))}  "
        f"{m.contacts} contacts  {m.debits} debits\n"
        f"  [dim]{len(result.records)} records -> {path}[/]\n")
    refusals = [r for r in result.records if r.record_type is RecordType.REFUSAL]
    if refusals:
        console.print(f"  [dim]{len(refusals)} refusals; try "
                      f"`recovery replay {refusals[0].event_id} --explain`[/]\n")
    else:
        first = next((r.event_id for r in result.records
                      if r.record_type is RecordType.EXECUTION), None)
        if first:
            console.print(f"  [dim]try `recovery replay {first} --explain`[/]\n")
    return 0
