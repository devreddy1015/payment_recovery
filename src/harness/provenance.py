"""Build-artifact provenance: the git SHA a generated file was built from.

This sits beside `wall_now()` for the same reason that one does. A generated HTML
file needs to say *which* commit produced it, or a reader cannot tell a fresh
artifact from a stale one -- and staleness in a build artifact is invisible by
default, which is how `make report` stayed broken for a day (BREAKAGE.md,
2026-08-30).

It lives in ONE module because there are now two generators that need it
(`src/eval/report.py` and `src/ui/walkthrough.py`), and the last time this repo let
one fact live in two places -- the arm label maps -- the second copy is what broke.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def git_sha() -> str:
    """Short HEAD SHA, or `"unknown"` outside a checkout.

    Never raises: a missing git is a degraded stamp on a report, not a failed build.
    """
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                             capture_output=True, text=True)
        return out.stdout.strip() or "unknown"
    except Exception:                                           # noqa: BLE001
        return "unknown"
