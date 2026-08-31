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

    ty = sub.add_parser("try", help="one raw Razorpay webhook in, the whole chain out")
    ty.add_argument("--event", type=Path, default=None,
                    help="payment.failed payload; omit or pass - to read stdin")
    ty.add_argument("--context", type=Path, default=None,
                    help="consent and history, which a webhook does not carry")
    ty.add_argument("--now", default=None,
                    help="decision instant; defaults to the webhook's own created_at")
    ty.add_argument("--signature", default=None,
                    help="X-Razorpay-Signature, verified against $RAZORPAY_WEBHOOK_SECRET")

    n = sub.add_parser("run", help="run one arm at one seed into out/audit.jsonl")
    n.add_argument("--arm", default="B")
    n.add_argument("--seed", type=int, default=7)
    n.add_argument("--path", type=Path, default=None)

    t = sub.add_parser("tail", help="stream audit.jsonl, one coloured line per record")
    t.add_argument("--follow", "-f", action="store_true")
    t.add_argument("--limit", type=int, default=40)
    t.add_argument("--path", type=Path, default=None)

    pa = sub.add_parser("parse", help="reply understanding")
    pa.add_argument("--eval", action="store_true")
    pa.add_argument("--corpus", type=Path, default=None)

    sub.add_parser("demo-ladder",
                   help="walk one customer up the intrusiveness ladder")

    sub.add_parser("outreach", help="render Hinglish messages from real event slots")

    sub.add_parser("chaos-duplicate",
                   help="deliver the same webhook three times and prove one charge")

    sub.add_parser("report", help="build out/report.html")

    wt = sub.add_parser("walkthrough",
                        help="build out/walkthrough.html from real CLI frames")
    wt.add_argument("--fast", action="store_true",
                    help="skip `make prove`, which shells out to pytest per invariant")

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

    if a.cmd == "run":
        from src.harness.single import run_one
        return run_one(a.arm, a.seed, a.path)

    if a.cmd == "tail":
        from src.audit.replay import _log_path
        from src.ui.tail import tail
        return tail(a.path or _log_path(), follow=a.follow, limit=a.limit)

    if a.cmd == "parse":
        from src.eval.replies import run_eval as parse_eval
        return parse_eval(a.corpus)

    if a.cmd == "demo-ladder":
        from src.ui.ladder import main as ladder
        return ladder()

    if a.cmd == "outreach":
        from src.ui.outreach import main as outreach
        return outreach()

    if a.cmd == "chaos-duplicate":
        from src.harness.duplicate_demo import main as dup
        return dup()

    if a.cmd == "explain":
        from src.ui.explain import explain
        return explain(a.proposal)

    if a.cmd == "try":
        from src.ui.try_event import try_event
        return try_event(a.event, context=a.context, now_raw=a.now,
                         signature=a.signature)

    if a.cmd == "report":
        from src.eval.report import build_report
        return build_report()

    if a.cmd == "walkthrough":
        from src.ui.walkthrough import main as walkthrough
        return walkthrough(include_slow=not a.fast)
    return 2


if __name__ == "__main__":
    sys.exit(main())
