from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="recovery", description="AI revenue recovery, with its own counterfactual")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("replay", help="reconstruct a decision chain from the audit log alone")
    r.add_argument("event_id")
    r.add_argument("--explain", action="store_true")
    r.add_argument("--fixture", type=Path, default=None,
                   help="render from a committed fixture instead of a run (Session 0 only)")

    e = sub.add_parser("eval", help="run the arms and print the rupee table")
    e.add_argument("--arms", default="A,B")
    e.add_argument("--seeds", type=int, default=30)
    e.add_argument("--jobs", type=int, default=0, help="parallel workers; 0 = auto")

    x = sub.add_parser("explain", help="print the rule ladder for a proposal, with citations")
    x.add_argument("--proposal", type=Path, required=True)

    sub.add_parser("report", help="build out/report.html")

    a = ap.parse_args(argv)

    if a.cmd == "replay":
        if a.fixture:
            from src.ui.frames import print_cold_open
            return print_cold_open(a.fixture)
        from src.audit.replay import replay_event
        return replay_event(a.event_id, explain=a.explain)

    if a.cmd == "eval":
        from src.eval.scoreboard import run_eval
        return run_eval(arms=[x.strip() for x in a.arms.split(",") if x.strip()], seeds=a.seeds, jobs=a.jobs)

    if a.cmd == "explain":
        from src.ui.explain import explain
        return explain(a.proposal)

    if a.cmd == "report":
        from src.eval.report import build_report
        return build_report()
    return 2


if __name__ == "__main__":
    sys.exit(main())
