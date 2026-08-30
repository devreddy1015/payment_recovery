"""The ONLY `random.Random` in the system.

Seeded from `(run_id, arm, event_id)` -- never from wall-clock time, never from
`os.urandom`, never once per process. Two consequences that matter:

  * an action taken only in Arm C cannot consume a draw Arm A would otherwise have
    seen, so the arms stay paired;
  * the world's answer to an action is derived from that action's own idempotency
    key, so a duplicate delivery, a reordering or a crash-and-resume cannot change
    what the world did. I6 is then a property of the system, not of the test.

Crash tests use ENUMERATED step indices. A repo whose headline claim is determinism
does not kill itself at a random point and then assert same-seed equality.
"""

from __future__ import annotations

import random

from src.core.enums import Arm
from src.core.types import RunId


def run_id(prefix: str, seed: int) -> RunId:
    return RunId(f"{prefix}_{seed:04d}")


def derive(*parts: object) -> random.Random:
    """`random.Random` seeded on a string is seeded via SHA-512 and is therefore
    stable across processes, machines and Python builds. `hash()` is not: it is
    salted per process unless PYTHONHASHSEED is pinned, and relying on that is how a
    determinism claim quietly stops being true."""
    return random.Random("|".join(str(p) for p in parts))
