"""The ONLY clock. Nothing outside `src/harness/` may call `datetime.now()`, and
`tests/arch/test_no_wall_clock.py` walks the AST of the whole tree to prove it.

The day loop takes ONE decision instant per logical day, at `tick_time` from
config/run.yaml. Proposals carry their own `scheduled_at` and the window rules are
evaluated against THAT: quiet hours constrain when a message is sent, not when a
decision is taken.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from src.core.config import load_yaml
from src.core.types import IST


def tick_time() -> time:
    h, m = (int(x) for x in str(load_yaml("run.yaml")["tick_time"]).split(":"))
    return time(hour=h, minute=m, tzinfo=IST)


def day_instants(start: datetime, horizon_days: int) -> list[datetime]:
    t = tick_time()
    return [
        (start + timedelta(days=d)).replace(
            hour=t.hour, minute=t.minute, second=0, microsecond=0, tzinfo=IST)
        for d in range(horizon_days)
    ]
