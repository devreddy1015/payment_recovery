"""`make walkthrough` -- one self-contained `out/walkthrough.html`.

The CLI is this project's interface, which means a reviewer who cannot clone the repo
sees none of it. This page is reach, not a dashboard: every terminal frame on it is
captured from the SAME renderer `recovery` calls, at the same 80 columns, with rich's
own colour intact. Nothing on the page is typed in.

**The page is pinned.** `tests/unit/test_walkthrough.py` re-renders every exhibit and
diffs it against the committed copy, so the page cannot drift from the code that
produced it. That test is the whole point of the file. `make report` was silently
broken for a day in August because the committed `report.html` opened fine and nobody
re-ran the build (BREAKAGE.md, 2026-08-30): a build artifact carries no signal about
the code that would rebuild it. This one carries a test instead of a promise.

No server, no state, no framework, and no network call at view time.
"""

from __future__ import annotations

import html
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from rich.console import Console
from rich.terminal_theme import TerminalTheme

from src.harness.clock import wall_now
from src.harness.provenance import git_sha

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "out" / "walkthrough.html"
#: A committed copy so a reviewer opens the artifact without a Python environment.
#: It carries its own SHA and timestamp, so staleness is visible rather than silent --
#: and the test diffs its frames against a fresh render, so staleness is also FATAL.
COMMITTED = ROOT / "docs" / "walkthrough.html"
CASES = ROOT / "tests" / "fixtures" / "cases"
RESULTS = ROOT / "docs" / "RESULTS.md"
COLD_OPEN = ROOT / "tests" / "fixtures" / "cold_open.json"
AGGRESSIVE = ROOT / "tests" / "fixtures" / "aggressive_retry.json"

#: docs/DEMO.md fixes terminal geometry at 80 columns. Capturing at anything else
#: would put a frame on this page that the recording cannot reproduce.
WIDTH = 80

#: The frames are dark in BOTH page themes, on purpose. A terminal capture that
#: repaints itself white stops reading as a terminal, and the two colours this repo
#: actually spends -- DENY red, RECOVERED green -- are calibrated against a dark
#: ground. Everything else on the page is quiet so those two carry all the signal.
TERM = TerminalTheme(
    (14, 17, 23), (199, 204, 214),
    [(14, 17, 23), (242, 85, 90), (61, 214, 140), (227, 179, 65),
     (110, 139, 255), (215, 123, 255), (76, 201, 224), (199, 204, 214)],
    [(107, 116, 132), (255, 122, 126), (94, 231, 164), (240, 200, 106),
     (144, 168, 255), (228, 158, 255), (118, 220, 238), (233, 237, 243)],
)


# --------------------------------------------------------------------------- #
# Exhibits -- one per frame docs/DEMO.md specifies
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Exhibit:
    """One captured frame, and the reason a reader should look at it.

    `beat` ties the exhibit to `docs/DEMO.md`, so the page is the video's running
    order rather than an arbitrary tour. `notice` is the single sentence a reviewer
    gets if they read nothing else in the panel.
    """
    id: str
    beat: str
    command: str
    heading: str
    notice: str
    render: Callable[[Console], int]
    group: str = ""
    slow: bool = False
    #: The width the CLI actually renders this frame at. Everything is 80 per
    #: docs/DEMO.md except `make prove`, which `src/ui/prove.py` sets to 100. That
    #: disagreement is real and is recorded rather than papered over: capturing prove
    #: at 80 would put a frame on this page that the CLI never prints, and the page's
    #: whole claim is that it does not do that.
    width: int = WIDTH
    #: False when the frame embeds content whose length the renderer does not choose
    #: -- a real SMS body is 150 characters and cannot be authored to fit 80, so rich
    #: wrapping it is correct behaviour rather than a broken frame. Everything else
    #: must fit unwrapped, which is what `tests/unit/test_walkthrough.py` checks by
    #: rendering at 200 columns and asserting the declared width.
    authored: bool = True


def _case_exhibits() -> list[Exhibit]:
    """The seven-case pack, in file order.

    Built from the directory rather than a hand-written list: a case added to
    `tests/fixtures/cases/` and not to this page would be an untested demo surface,
    and `tests/unit/test_walkthrough.py` asserts the two stay equal.
    """
    from src.ui.try_event import try_event

    notices = {
        "01_insufficient_funds_upi":
            "Tier 0 proposes the NOTICE, not the retry. The cl.6(a) pre-debit notice "
            "needs 24 hours to mature, so on this event a retry is not yet an action "
            "the proposer is allowed to want.",
        "02_notice_matured_debit":
            "The gate does not refuse the debit -- it moves it. NPCI's permitted "
            "window puts the retry at 13:00, and MODIFY returns a complete "
            "replacement proposal rather than patching a field.",
        "03_opt_out_absorbing":
            "Opt-out is absorbing: no expiry, no cooling-off, no exception, on any "
            "channel, for the rest of the run.",
        "04_issuer_down":
            "The bank is down, not the customer. The contact is suppressed and the "
            "mandate attempt is NOT consumed -- spending one here would cost a "
            "retry the customer never had a chance to pass.",
        "05_ambiguous_handoff":
            "Escalation here means intrusiveness. HUMAN_HANDOFF is a rung, and the "
            "ladder is monotone: it cannot be reached by skipping one.",
        "06_inferred_consent_lapsed":
            "Same bytes, opposite verdict. FULLY_BLOCKED alone stays lawful for "
            "service under inferred consent (TRAI memorandum para 39); it is the "
            "DISCHARGED contract that lapses it under DPDP s.7(a).",
        "07_out_of_enum_source":
            "Razorpay's own netbanking sample carries error_source=bank, which is "
            "not in their documented list. The parser tolerates it instead of "
            "crashing on the vendor's own payload.",
    }
    out = []
    for payload in sorted(p for p in CASES.glob("*.json")
                          if not p.name.endswith(".context.json")):
        stem = payload.stem
        ctx = CASES / f"{stem}.context.json"
        ctx = ctx if ctx.exists() else None
        cmd = f"recovery try --event tests/fixtures/cases/{payload.name}"
        if ctx:
            cmd += f" --context tests/fixtures/cases/{ctx.name}"
        out.append(Exhibit(
            id=stem, beat="Case pack", command=cmd, group="cases",
            heading=stem.split("_", 1)[1].replace("_", " "),
            notice=notices.get(stem, ""),
            render=lambda c, p=payload, x=ctx: try_event(p, context=x, console=c),
        ))
    return out


def exhibits() -> list[Exhibit]:
    from src.harness.duplicate_demo import main as duplicate_demo
    from src.ui.explain import explain
    from src.ui.frames import print_cold_open
    from src.ui.ladder import main as ladder
    from src.ui.outreach import render_adversarial, render_five
    from src.ui.prove import main as prove

    return [
        Exhibit(
            "cold_open", "Beat 1", "make demo-frame",
            "It wanted to charge. The gate said no. It got paid anyway.",
            "The whole thesis in one frame: a calibrated prior said retry, a named RBI "
            "clause said not yet, and the rebooked debit was paid. Zero model calls, "
            "by design -- this frame survives every cut on the cut list.",
            lambda c: print_cold_open(COLD_OPEN, console=c),
        ),
        Exhibit(
            "explain", "Beat 2", "make explain",
            "The rule ladder, with citations",
            "Seventeen rules evaluated against one deliberately aggressive proposal. "
            "Every rule that fires prints its basis and its citation, and the verdict "
            "is the strictest one -- DENY over MODIFY over ALLOW.",
            lambda c: explain(AGGRESSIVE, console=c),
        ),
        *_case_exhibits(),
        Exhibit(
            "outreach", "Beat 6", "make outreach",
            "Five messages that cannot invent a number",
            "Slot-constrained generation: every numeral in every body traces to a "
            "validated slot value. I7 rejects any numeral -- ASCII or Devanagari -- "
            "that is not in the slots.",
            lambda c: render_five(c), authored=False,
        ),
        Exhibit(
            "adversarial", "Beat 7", "make outreach-adversarial",
            "The word 'off' flips the verdict",
            "A promotional token reclassifies a Service message as Promotional, which "
            "costs it its inferred-consent basis. The model is overruled and made to "
            "regenerate.",
            lambda c: render_adversarial(c),
        ),
        Exhibit(
            "ladder", "Beat 8", "make demo-ladder",
            "Every rung, and the silence after a promise",
            "The ladder is monotone and VOICE is disabled by config, so it never "
            "executes. Then she names a date -- and the system does nothing at all "
            "for three days. That is the feature.",
            lambda c: ladder(console=c),
        ),
        Exhibit(
            "duplicate", "Chaos", "make chaos-duplicate",
            "The same webhook three times, one charge",
            "Razorpay retries a webhook for 24 hours, so duplicates are the normal "
            "case rather than the fault case. Each duplicate is logged explicitly, "
            "never silently dropped.",
            lambda c: duplicate_demo(console=c),
        ),
        Exhibit(
            "prove", "Beat 11", "make prove",
            "Nine guarantees, each one a test",
            "Every row runs its own test file and prints the generated case count. "
            "The property rows are 500 Hypothesis examples each, derandomised -- a "
            "repo whose headline claim is determinism cannot have a random suite.",
            lambda c: prove(console=c), slow=True, width=100,
        ),
    ]


# --------------------------------------------------------------------------- #
# Capture
# --------------------------------------------------------------------------- #

def capture(ex: Exhibit) -> tuple[str, str]:
    """Render one exhibit into (plain text, coloured HTML fragment).

    The console writes to a throwaway buffer, not stdout: generating the page must
    not spray ANSI over the terminal that asked for it.
    """
    console = Console(width=ex.width, file=io.StringIO(), record=True,
                      force_terminal=True, color_system="truecolor",
                      highlight=False, soft_wrap=False)
    rc = ex.render(console)
    if rc not in (0, None):
        raise RuntimeError(f"exhibit {ex.id!r} exited {rc}")
    return (console.export_text(clear=False),
            console.export_html(theme=TERM, code_format="{code}",
                                inline_styles=True, clear=False))


def frames_from_page(page: str) -> dict[str, str]:
    """Pull the captured plain text back out of a rendered page, by exhibit id.

    The test uses this to diff a committed page against a fresh render. The text is
    carried in a data attribute rather than re-derived from the coloured markup,
    because unescaping spans to compare them would be a second parser to get wrong.
    """
    found = {}
    for m in re.finditer(r'<pre class="term" data-id="([^"]+)" data-text="([^"]*)"',
                         page):
        found[m.group(1)] = html.unescape(m.group(2))
    return found


# --------------------------------------------------------------------------- #
# The page
# --------------------------------------------------------------------------- #

CSS = """
:root{
  --paper:#f6f7f9; --card:#ffffff; --ink:#171a21; --muted:#5c6472;
  --rule:#e1e5ec; --accent:#2f3fa8; --accent-soft:#eceffb;
  --term-bg:#0e1117; --term-fg:#c7ccd6; --term-rule:#232833;
}
@media (prefers-color-scheme:dark){
  :root:not([data-theme="light"]){
    --paper:#12151c; --card:#191d26; --ink:#e6e9ef; --muted:#98a0b0;
    --rule:#262c38; --accent:#8b9bff; --accent-soft:#1c2233;
  }
}
:root[data-theme="dark"]{
  --paper:#12151c; --card:#191d26; --ink:#e6e9ef; --muted:#98a0b0;
  --rule:#262c38; --accent:#8b9bff; --accent-soft:#1c2233;
}
*{box-sizing:border-box}
body{
  margin:0; background:var(--paper); color:var(--ink);
  font:16px/1.65 system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
  -webkit-font-smoothing:antialiased;
}
.shell{max-width:1180px;margin:0 auto;padding:0 24px;display:grid;
  grid-template-columns:210px minmax(0,1fr);gap:56px;align-items:start}
@media (max-width:900px){
  .shell{grid-template-columns:minmax(0,1fr);gap:0}
  nav.rail{position:static;border-right:0;border-bottom:1px solid var(--rule);
    margin-bottom:32px;padding-bottom:20px}
}
/* ---- masthead ---- */
header.top{border-bottom:1px solid var(--rule);background:var(--card)}
.top .shell{display:block;padding-top:56px;padding-bottom:40px}
.eyebrow{font:500 12px/1.4 ui-monospace,"SF Mono","Cascadia Mono","DejaVu Sans Mono",Menlo,Consolas,monospace;
  letter-spacing:.14em;text-transform:uppercase;color:var(--accent);margin:0 0 14px}
h1{font:600 40px/1.12 "Iowan Old Style",Georgia,"Times New Roman",serif;margin:0 0 14px;
  letter-spacing:-.02em;text-wrap:balance;max-width:20ch}
.lede{margin:0;max-width:62ch;color:var(--muted);font-size:17px}
.stamp{margin:24px 0 0;font:400 13px/1.7 ui-monospace,"SF Mono","Cascadia Mono","DejaVu Sans Mono",Menlo,Consolas,monospace;
  color:var(--muted)}
.stamp b{color:var(--ink);font-weight:500}
/* ---- rail ---- */
nav.rail{position:sticky;top:0;padding:40px 0;border-right:1px solid var(--rule)}
nav.rail h2{font:500 11px/1 ui-monospace,"SF Mono","Cascadia Mono","DejaVu Sans Mono",Menlo,Consolas,monospace;
  letter-spacing:.14em;text-transform:uppercase;color:var(--muted);margin:0 0 16px}
nav.rail ol{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;
  gap:2px}
nav.rail a{display:flex;gap:10px;text-decoration:none;color:var(--muted);
  font-size:14px;padding:6px 10px 6px 0;border-radius:4px}
nav.rail a:hover,nav.rail a:focus-visible{color:var(--accent)}
nav.rail .n{font:500 12px/1.7 ui-monospace,"SF Mono","Cascadia Mono","DejaVu Sans Mono",Menlo,Consolas,monospace;
  color:var(--accent);min-width:22px}
main{padding:40px 0 120px;min-width:0;display:flex;flex-direction:column;gap:64px}
/* ---- sections ---- */
section{scroll-margin-top:24px}
section>h2{font:600 26px/1.25 "Iowan Old Style",Georgia,"Times New Roman",serif;margin:0 0 10px;
  letter-spacing:-.01em;text-wrap:balance}
.beat{font:500 11px/1 ui-monospace,"SF Mono","Cascadia Mono","DejaVu Sans Mono",Menlo,Consolas,monospace;letter-spacing:.14em;
  text-transform:uppercase;color:var(--accent);margin:0 0 10px}
.notice{margin:0 0 20px;max-width:66ch;color:var(--muted)}
p{margin:0 0 14px;max-width:66ch}
p.body{color:var(--ink)}
a{color:var(--accent)}
/* ---- terminal ---- */
.term-wrap{border:1px solid var(--term-rule);border-radius:7px;overflow:hidden;
  background:var(--term-bg)}
.term-bar{display:flex;align-items:center;gap:10px;padding:9px 14px;
  border-bottom:1px solid var(--term-rule);
  font:400 12.5px/1.4 ui-monospace,"SF Mono","Cascadia Mono","DejaVu Sans Mono",Menlo,Consolas,monospace;color:#7d8798}
.term-bar .dot{width:9px;height:9px;border-radius:50%;background:#2c3340;flex:0 0 auto}
.term-bar code{color:#9aa4b6;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.term-bar .cols{margin-left:auto;color:#5d6675;flex:0 0 auto;font-size:11.5px;letter-spacing:.06em}
.term-scroll{overflow-x:auto;padding:16px 18px 18px}
pre.term{margin:0;color:var(--term-fg);
  font:13px/1.5 ui-monospace,"SF Mono","Cascadia Mono","DejaVu Sans Mono",Menlo,Consolas,monospace;
  white-space:pre}
/* ---- tabs ---- */
.tabs{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 18px}
.tabs button{font:500 12.5px/1 ui-monospace,"SF Mono","Cascadia Mono","DejaVu Sans Mono",Menlo,Consolas,monospace;
  padding:8px 11px;border:1px solid var(--rule);background:var(--card);
  color:var(--muted);border-radius:5px;cursor:pointer}
.tabs button:hover{color:var(--ink)}
.tabs button[aria-selected="true"]{background:var(--accent-soft);
  border-color:var(--accent);color:var(--accent)}
.tabs button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.case-head{font:600 17px/1.3 "Iowan Old Style",Georgia,"Times New Roman",serif;margin:0 0 8px}
/* ---- tables ---- */
.tbl{overflow-x:auto;border:1px solid var(--rule);border-radius:7px;
  background:var(--card)}
table{border-collapse:collapse;width:100%;font-size:14px;
  font-variant-numeric:tabular-nums}
th,td{padding:9px 14px;border-bottom:1px solid var(--rule);text-align:right;
  white-space:nowrap}
th:first-child,td:first-child{text-align:left}
tr:last-child td{border-bottom:0}
th{font:500 11px/1.4 ui-monospace,"SF Mono","Cascadia Mono","DejaVu Sans Mono",Menlo,Consolas,monospace;letter-spacing:.08em;
  text-transform:uppercase;color:var(--muted)}
td code{font:13px/1 ui-monospace,"SF Mono","Cascadia Mono","DejaVu Sans Mono",Menlo,Consolas,monospace;color:var(--ink)}
/* ---- callout ---- */
.note{border-left:2px solid var(--accent);padding:2px 0 2px 18px;color:var(--muted);
  margin:0 0 20px;max-width:64ch}
.caption{color:var(--muted);font-size:13.5px;margin:10px 0 0;max-width:66ch}
footer{border-top:1px solid var(--rule);background:var(--card);
  padding:40px 0 64px;color:var(--muted);font-size:14px}
footer .shell{display:block}
footer code{font-family:ui-monospace,"SF Mono","Cascadia Mono","DejaVu Sans Mono",Menlo,Consolas,monospace;font-size:13px}
@media (prefers-reduced-motion:reduce){*{animation:none!important;
  transition:none!important}}
"""

JS = """
document.querySelectorAll('[data-tabs]').forEach(function(group){
  var buttons = group.querySelectorAll('button[data-target]');
  buttons.forEach(function(btn){
    btn.addEventListener('click', function(){
      buttons.forEach(function(b){
        b.setAttribute('aria-selected', String(b === btn));
        document.getElementById(b.dataset.target).hidden = (b !== btn);
      });
    });
  });
});
"""


def _md_table(section: str) -> str:
    """Lift one markdown table out of docs/RESULTS.md by its heading.

    Read rather than recomputed. RESULTS.md is generated by `src/eval/headline.py`
    from a real 30-seed run and diffed by `tests/unit/test_results_doc.py`, so
    reading it keeps ONE source for the headline number. Recomputing it here would
    be a second copy, which is the mistake that broke `make report`.
    """
    text = RESULTS.read_text(encoding="utf-8")
    body = text.split(f"## {section}", 1)[1]
    rows = [ln for ln in body.splitlines() if ln.startswith("|")]
    if not rows:
        raise ValueError(f"no table under '## {section}' in {RESULTS.name}")
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    head, data = cells[0], cells[2:]          # cells[1] is the ---|--- separator

    def fmt(v: str) -> str:
        v = html.escape(v)
        v = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", v)
        return re.sub(r"`(.+?)`", r"<code>\1</code>", v)

    out = ["<div class='tbl'><table><thead><tr>"]
    out += [f"<th>{fmt(h)}</th>" for h in head]
    out.append("</tr></thead><tbody>")
    for row in data:
        out.append("<tr>" + "".join(f"<td>{fmt(c)}</td>" for c in row) + "</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


def _term(ex: Exhibit, text: str, frag: str, *, hidden: bool = False) -> str:
    """One terminal pane. `data-text` carries the plain capture so the test can
    diff a committed page against a fresh render without parsing the colour."""
    return (
        f"<div class='term-wrap'{' hidden' if hidden else ''} id='pane-{ex.id}'>"
        f"<div class='term-bar'><span class='dot'></span>"
        f"<code>$ {html.escape(ex.command)}</code>"
        f"<span class='cols'>{ex.width} cols</span></div>"
        f"<div class='term-scroll'>"
        f"<pre class=\"term\" data-id=\"{html.escape(ex.id)}\" "
        f"data-text=\"{html.escape(text, quote=True)}\">{frag}</pre>"
        f"</div></div>"
    )


def build(*, include_slow: bool = True, standalone: bool = True) -> str:
    """Render the page. `standalone=False` drops the document wrapper, for hosts
    that supply their own `<head>`."""
    items = [e for e in exhibits() if include_slow or not e.slow]
    caps = {e.id: capture(e) for e in items}

    singles = [e for e in items if not e.group]
    cases = [e for e in items if e.group == "cases"]

    nav = ["<nav class='rail'><h2>Exhibits</h2><ol>"]
    body: list[str] = []
    n = 0

    def link(anchor: str, label: str) -> None:
        nonlocal n
        n += 1
        nav.append(f"<li><a href='#{anchor}'><span class='n'>{n:02d}</span>"
                   f"<span>{html.escape(label)}</span></a></li>")

    for ex in singles:
        if ex.id == "explain":                       # the number goes between these
            link("number", "The number")
            body.append(
                "<section id='number'><p class='beat'>Beat 3 &middot; the counterfactual</p>"
                "<h2>What it recovered, against Razorpay's own documented behaviour</h2>"
                "<p class='notice'>Read the rails, not the pool. Arm B is a different "
                "incumbent on every rail, and pooling averages over four of them. "
                "Pooled, this system is slightly <b>behind</b> &mdash; that row stays on "
                "the page.</p>"
                "<div class='note'>Ground truth is a function of the seed alone, so "
                "every arm faces the same customer with the same true failure cause on "
                "the same day. Every interval is a <b>paired bootstrap on the per-seed "
                "difference</b>, never three independent CIs on shared populations.</div>"
                + _md_table("The headline: Arm C against Arm B, paired bootstrap 95% CI")
                + "<p class='caption'>Read from <code>docs/RESULTS.md</code>, which "
                "<code>src/eval/headline.py</code> generates from a real 30-seed run and "
                "<code>tests/unit/test_results_doc.py</code> regenerates and diffs. No "
                "number on this page was typed by hand.</p>"
                + _md_table("Per arm, mean per seed")
                + "<p class='caption'>Arm D is this same agent with the gate removed. "
                "Its last column counts <b>breaches of encoded policy rules</b> &mdash; "
                "my predicates on my population, not violations of law. That is the "
                "price of the gate, measured rather than asserted.</p></section>")

        link(ex.id, ex.heading if ex.id != "cold_open" else "Cold open")
        text, frag = caps[ex.id]
        body.append(
            f"<section id='{ex.id}'><p class='beat'>{html.escape(ex.beat)}</p>"
            f"<h2>{html.escape(ex.heading)}</h2>"
            f"<p class='notice'>{html.escape(ex.notice)}</p>"
            + _term(ex, text, frag) + "</section>")

        if ex.id == "explain" and cases:
            link("cases", "The case pack")
            tabs = "".join(
                f"<button role='tab' data-target='pane-{c.id}' "
                f"aria-selected='{str(i == 0).lower()}'>{html.escape(c.id[:2])} "
                f"{html.escape(c.heading)}</button>" for i, c in enumerate(cases))
            panes = "".join(
                f"<div id='case-{c.id}'{'' if i == 0 else ' hidden'}>"
                f"<p class='case-head'>{html.escape(c.heading)}</p>"
                f"<p class='notice'>{html.escape(c.notice)}</p></div>"
                for i, c in enumerate(cases))
            frames = "".join(_term(c, *caps[c.id], hidden=(i != 0))
                             for i, c in enumerate(cases))
            body.append(
                "<section id='cases'><p class='beat'>One webhook in, the whole chain out</p>"
                "<h2>The case pack</h2>"
                "<p class='notice'>Seven real Razorpay <code>payment.failed</code> "
                "envelopes, parsed by the same ingest the harness uses. A webhook "
                "carries no consent, no preference and none of our history, so every "
                "frame prints what it assumed before it prints a verdict.</p>"
                f"<div class='tabs' data-tabs role='tablist'>{tabs}</div>"
                f"{panes}{frames}</section>")

    nav.append("</ol></nav>")

    page = (
        "<header class='top'><div class='shell'>"
        "<p class='eyebrow'>Control Arm &middot; generated walkthrough</p>"
        "<h1>It wanted to charge. The gate said no. It got paid anyway.</h1>"
        "<p class='lede'>A revenue-recovery agent for Indian payment failures that "
        "ships with its own counterfactual. Every frame below is captured from the "
        "same renderer the CLI calls, at the same 80 columns. Nothing here is a "
        "screenshot and nothing is typed in.</p>"
        f"<p class='stamp'>generated <b>{wall_now():%Y-%m-%d %H:%M}</b> IST &middot; "
        f"git <b>{git_sha()}</b> &middot; <b>{len(items)}</b> exhibits &middot; "
        f"RECOVERY_LLM=replay &middot; 0 network calls at view time</p>"
        "</div></header>"
        "<div class='shell'>" + "".join(nav) + "<main>" + "".join(body) +
        "<section id='reproduce'><p class='beat'>Reproduce</p>"
        "<h2>Every frame on this page, from a clean clone</h2>"
        "<p class='body'>No API key is needed. Model responses are a committed "
        "hash-keyed cache and <code>RECOVERY_LLM=replay</code> is the default, which "
        "hard-fails on a cache miss rather than quietly calling out.</p>"
        "<div class='term-wrap'><div class='term-bar'><span class='dot'></span>"
        "<code>$ make</code></div><div class='term-scroll'><pre class='term'>"
        "make prove          # the nine guarantees, each one a test\n"
        "make cases          # the seven-case pack, back to back\n"
        "make eval SEEDS=30  # the arm table and the per-rail lift\n"
        "make report         # out/report.html, the measurement report\n"
        "make walkthrough    # this page</pre></div></div>"
        "<p class='caption'>This page is regenerated by "
        "<code>src/ui/walkthrough.py</code> and pinned by "
        "<code>tests/unit/test_walkthrough.py</code>, which re-renders every exhibit "
        "and diffs it against the committed copy. A stale page is a failing test, not "
        "a file that still opens.</p></section>"
        "</main></div>"
        "<footer><div class='shell'>"
        "<p><b>What this page does not prove.</b> The lift is measured on a simulator "
        "written by the same person who wrote the agent, so it is a property of that "
        "failure model and not of the Indian payments market. The invariants are a "
        "different kind of claim: they are machine-checked over generated inputs, "
        "under duplicate and out-of-order delivery and a process crash at every "
        "enumerated step.</p>"
        "<p>Arm D's counter reads <b>breaches of encoded policy rules</b>. It is never "
        "a count of violations of law.</p>"
        "</div></footer>"
        f"<script>{JS}</script>"
    )

    if not standalone:
        # Title first, before the stylesheet: hosts that supply their own <head> scan
        # only the opening bytes of the file for it.
        return f"<title>Control Arm Walkthrough</title><style>{CSS}</style>{page}"
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Control Arm Walkthrough</title>"
        f"<style>{CSS}</style>"
        "<script>window.va=window.va||function(){(window.vaq=window.vaq||[]).push(arguments);};</script>"
        "<script defer src='/_vercel/insights/script.js'></script>"
        "</head><body>{page}</body></html>"
    )


def main(*, include_slow: bool = True) -> int:
    page = build(include_slow=include_slow)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page, encoding="utf-8")
    COMMITTED.write_text(page, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} and {COMMITTED.relative_to(ROOT)} "
          f"({len(page.encode()) // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
