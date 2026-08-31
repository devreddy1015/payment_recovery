"""`make site` -- assemble `public/`, the directory Vercel serves.

Vercel runs **no build** for this project. A build there would have to install
matplotlib and shell out to pytest (`make prove` runs one pytest process per
invariant), and a deploy that can fail for reasons unrelated to the deploy is worse
than a committed artifact. So `public/` holds generated files, committed, and
`tests/unit/test_site.py` asserts they are byte-identical to the ones in `docs/`.

That test is the point. `public/` is the third place a generated page lives, and the
last time this repo let one fact live in two places -- the arm label maps -- the
second copy is what broke. Here the copies are checked rather than trusted.

Nothing outside `public/` is served, which is deliberate: `vercel.json` pins
`outputDirectory`, so publishing the site does not publish the source tree as a
website. The source is public on GitHub because it is a submission, which is a
different decision made in a different place.
"""

from __future__ import annotations

import html
import re
import shutil
from pathlib import Path

from src.harness.clock import wall_now
from src.harness.provenance import git_sha
from src.ui.walkthrough import CSS

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "public"
DOCS = ROOT / "docs"

#: (source in docs/, name on the site, title, blurb). Order is the order on the page.
PAGES = (
    ("walkthrough.html", "walkthrough.html", "The walkthrough",
     "Fourteen terminal frames captured from the real CLI: a money action refused by a "
     "named RBI clause, rebooked, and paid. The seven-case webhook pack. The guarantee "
     "table. Nothing on it is a screenshot."),
    ("report.html", "report.html", "The measurement report",
     "Per-rail lift against Razorpay's own documented behaviour, paired bootstrap "
     "intervals on the per-seed delta, the price of the gate, the crossover point, and "
     "the misspecification sweep. Including the rail where this loses."),
)

EXTRA_CSS = """
.hero{padding:96px 0 8px}
.cards{display:grid;gap:18px;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));
  margin:36px 0 0;padding:0;list-style:none}
.card{display:flex;flex-direction:column;gap:10px;padding:26px 24px 24px;
  border:1px solid var(--rule);border-radius:9px;background:var(--card);
  text-decoration:none;color:inherit}
.card:hover,.card:focus-visible{border-color:var(--accent)}
.card h3{margin:0;font:600 20px/1.3 "Iowan Old Style",Georgia,"Times New Roman",serif;
  letter-spacing:-.01em}
.card p{margin:0;color:var(--muted);font-size:14.5px;max-width:none}
.card .go{margin-top:auto;padding-top:8px;color:var(--accent);
  font:500 12px/1 ui-monospace,"SF Mono","Cascadia Mono","DejaVu Sans Mono",Menlo,monospace;
  letter-spacing:.1em;text-transform:uppercase}
main.solo{padding:0 0 120px;display:flex;flex-direction:column;gap:56px}
.shell.one{grid-template-columns:minmax(0,1fr);gap:0}
"""


def _index() -> str:
    cards = "".join(
        f"<a class='card' href='{html.escape(name)}'>"
        f"<h3>{html.escape(title)}</h3><p>{html.escape(blurb)}</p>"
        f"<span class='go'>Open &rarr;</span></a>"
        for _, name, title, blurb in PAGES)

    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Control Arm</title>"
        "<meta name='description' content='A revenue-recovery agent for Indian payment "
        "failures that ships with its own counterfactual.'>"
        f"<style>{CSS}{EXTRA_CSS}</style>"
        "<script>window.va=window.va||function(){(window.vaq=window.vaq||[]).push(arguments);};</script>"
        "<script defer src='/_vercel/insights/script.js'></script>"
        "</head><body>"
        "<header class='top'><div class='shell one'>"
        "<p class='eyebrow'>Control Arm</p>"
        "<h1>A recovery agent that ships with its own counterfactual.</h1>"
        "<p class='lede'>It classifies a failed Indian payment, proposes a bounded "
        "recovery action, submits that action to a policy gate carrying real regulatory "
        "and platform citations, and executes only what the gate allows &mdash; then "
        "measures the whole thing against control arms and reports incremental lift per "
        "payment rail, with a paired confidence interval.</p>"
        f"<p class='stamp'>built <b>{wall_now():%Y-%m-%d %H:%M}</b> IST &middot; "
        f"git <b>{git_sha()}</b> &middot; static, no server, no network call at view time"
        "</p>"
        "</div></header>"
        "<div class='shell one'><main class='solo'>"
        f"<section class='hero'><ul class='cards' style='margin-top:0'>{cards}</ul>"
        "</section>"
        "<section><h2>What these pages do not prove</h2>"
        "<p class='body'>The lift is measured on a simulator written by the same person "
        "who wrote the agent, so it is a property of that failure model and not of the "
        "Indian payments market. Pooled across rails this system is slightly "
        "<b>behind</b> the incumbent, and that row is on the page rather than dropped "
        "from it.</p>"
        "<p class='body'>The invariants are a different kind of claim. They are "
        "machine-checked over generated inputs, under duplicate and out-of-order webhook "
        "delivery and a process crash at every enumerated step. Arm D's counter reads "
        "<b>breaches of encoded policy rules</b> &mdash; never violations of law.</p>"
        "</section>"
        "</main></div>"
        "<footer><div class='shell one'><p>Generated by <code>make site</code> from the "
        "same renderers the CLI calls. Both pages are byte-identical to the copies in "
        "<code>docs/</code>, which <code>tests/unit/test_site.py</code> checks.</p>"
        "</div></footer></body></html>"
    )


def main() -> int:
    PUBLIC.mkdir(parents=True, exist_ok=True)
    missing = [src for src, *_ in PAGES if not (DOCS / src).exists()]
    if missing:
        print(f"missing generated pages: {missing}\n"
              f"run `make walkthrough` and `make report` first")
        return 1

    for src, name, *_ in PAGES:
        shutil.copyfile(DOCS / src, PUBLIC / name)
    (PUBLIC / "index.html").write_text(_index(), encoding="utf-8")

    # Each generated page burns in the SHA it was built from. If that is not HEAD, the
    # site would ship numbers produced by code the visitor cannot see. Warn loudly
    # rather than fail: rebuilding report.html takes four minutes and that is the
    # operator's call, not this script's.
    head = git_sha()
    for _, name, title, _ in PAGES:
        text = (PUBLIC / name).read_text(encoding="utf-8", errors="ignore")
        found = re.search(r"git <b>([0-9a-f]+)</b>|git <code>([0-9a-f]+)</code>", text)
        built = (found.group(1) or found.group(2)) if found else None
        if built and built != head:
            print(f"  WARNING  {name} was built at {built}, HEAD is {head}. "
                  f"Rebuild it before deploying or the site ships stale numbers.")

    total = sum(p.stat().st_size for p in PUBLIC.glob("*.html"))
    print(f"wrote {PUBLIC.relative_to(ROOT)}/ "
          f"({len(list(PUBLIC.glob('*.html')))} pages, {total // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
