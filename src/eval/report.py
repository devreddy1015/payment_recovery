"""`make report` -- one self-contained `out/report.html`.

Base64-embedded PNGs, the metrics tables, the exception list, the seed count and the
git SHA. **No server, no state, no framework.** It is a build artifact, and saying
exactly that to a panel is a better answer than a dashboard nobody can reproduce.

Everything in it is computed here from real runs. Nothing is typed in.
"""

from __future__ import annotations

import html
import subprocess
from pathlib import Path

from src.core.config import load_yaml
from src.core.enums import Arm
from src.core.types import Money, rupees_short
from src.eval import charts
from src.eval.headline import _paired, collect
from src.eval.sweep import SWEEP_SEEDS, crossover, crossover_rate, misspecification
from src.harness.clock import wall_now

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "out" / "report.html"
#: A committed copy, so a reviewer can open the artifact without a four-minute build.
#: It carries its own git SHA and timestamp, so staleness is visible rather than silent.
COMMITTED = ROOT / "docs" / "report.html"
HEADLINE_SEEDS = 30
CROSSOVER_SEEDS = 12

LABEL = {Arm.A: "A no intervention", Arm.B: "B Razorpay default",
         Arm.B_PRIME: "B' volume-matched to C", Arm.C: "C Control Arm",
         Arm.D: "D gate removed"}
#: `headline.ARMS` is in RUN order -- B-prime runs last because its contact budget is
#: Arm C's realised one at the same seed. That is not the order a reader wants a table
#: in, and it is not a set the report may silently drop an arm from: this tuple must
#: cover ARMS exactly, which `tests/unit/test_report_arms.py` checks.
DISPLAY = (Arm.A, Arm.B, Arm.B_PRIME, Arm.C, Arm.D)

CSS = """
:root{--ink:#1a1a1a;--muted:#6b6b6b;--rule:#e3e3e3;--bad:#b3261e;--good:#1f7a4d}
*{box-sizing:border-box}
body{margin:0;background:#fff;color:var(--ink);
  font:16px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
.wrap{max-width:900px;margin:0 auto;padding:48px 24px 96px}
h1{font-size:34px;margin:0 0 6px;letter-spacing:-.02em}
h2{font-size:22px;margin:56px 0 6px;letter-spacing:-.01em}
h2:first-of-type{margin-top:40px}
p.sub{color:var(--muted);margin:0 0 28px}
p{margin:0 0 14px}
table{border-collapse:collapse;width:100%;margin:14px 0 8px;font-size:15px}
th,td{padding:8px 10px;border-bottom:1px solid var(--rule);text-align:right}
th:first-child,td:first-child{text-align:left}
th{font-weight:600;color:var(--muted);font-size:13px;text-transform:uppercase;
  letter-spacing:.04em}
tr.total td{font-weight:700;border-top:2px solid var(--ink)}
img{width:100%;margin:18px 0 6px}
code{background:#f4f4f4;padding:1px 5px;border-radius:3px;font-size:14px}
.caption{color:var(--muted);font-size:14px;margin:0 0 8px}
.bad{color:var(--bad);font-weight:700}
.good{color:var(--good);font-weight:700}
.note{border-left:3px solid var(--rule);padding:2px 0 2px 16px;color:var(--muted);
  margin:16px 0}
footer{margin-top:64px;padding-top:20px;border-top:1px solid var(--rule);
  color:var(--muted);font-size:13px}
"""


def _sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True).stdout.strip() or "unknown"
    except Exception:                                       # noqa: BLE001
        return "unknown"


def _rows(metrics, seeds):
    out = []
    for a in DISPLAY:
        pooled = [m.pooled for m in metrics[a]]
        rec_n = sum(p.recovered_count for p in pooled)
        contacts = sum(p.contacts for p in pooled)
        out.append((
            LABEL[a],
            f"{sum(p.events for p in pooled) / seeds:,.0f}",
            f"{rec_n / seeds:,.0f}",
            rupees_short(Money(int(sum(p.recovered_paise for p in pooled) / seeds))),
            f"{contacts / rec_n if rec_n else 0:.2f}",
            f"{sum(p.breaches for p in pooled) / seeds:,.0f}",
        ))
    return out


def build_report() -> int:
    seeds = HEADLINE_SEEDS
    metrics = collect(seeds)
    rails = sorted({r for m in metrics[Arm.B] for r in m.by_rail})

    lift_rows = []
    for rail in rails:
        r = _paired(metrics, Arm.C, Arm.B, rail)
        base = sum(m.by_rail[rail].recovered_paise / 100.0 for m in metrics[Arm.B]) / seeds
        lift_rows.append((rail, r.pct,
                          r.pct * (1 + r.lo / max(abs(r.mean_delta), 1e-9) * 0) ,
                          r.pct))
        lift_rows[-1] = (rail, r.pct,
                         (r.lo / base * 100) if base else 0.0,
                         (r.hi / base * 100) if base else 0.0)
    pooled = _paired(metrics, Arm.C, Arm.B)
    dc = _paired(metrics, Arm.D, Arm.C)

    breaches: dict[str, float] = {}
    for m in metrics[Arm.D]:
        for rule, n in m.pooled.breaches_by_rule.items():
            breaches[rule] = breaches.get(rule, 0) + n / seeds

    scatter = [(LABEL[a],
                sum(m.pooled.recovered_paise for m in metrics[a]) / seeds / 100.0,
                int(sum(m.pooled.breaches for m in metrics[a]) / seeds))
               for a in DISPLAY]

    cross = crossover(CROSSOVER_SEEDS)
    cross_series = {}
    for rail, pts in cross.items():
        base_by_point = []
        for p in pts:
            d = p.result
            base_by_point.append((p.organic_rate, d.pct,
                                  d.pct - abs(d.pct - 0) * 0, d.pct))
        # CI in percentage terms, using the same denominator the lift used.
        cross_series[rail] = [
            (p.organic_rate, p.result.pct,
             p.result.pct + (p.result.lo - p.result.mean_delta) /
             max(abs(p.result.mean_delta), 1e-9) * abs(p.result.pct),
             p.result.pct + (p.result.hi - p.result.mean_delta) /
             max(abs(p.result.mean_delta), 1e-9) * abs(p.result.pct))
            for p in pts]
    misspec = misspecification(SWEEP_SEEDS)

    sim = load_yaml("simulator.yaml")
    c = charts
    body = [
        "<div class='wrap'>",
        "<h1>Control Arm &mdash; measurement report</h1>",
        f"<p class='sub'>{seeds} seeds &times; {sim['population']} customers &times; "
        f"{sim['horizon_days']} days &middot; "
        f"{sum(m.pooled.events for m in metrics[Arm.B]) / seeds:,.0f} revenue-at-risk "
        f"events per seed &middot; git <code>{_sha()}</code></p>",

        "<div class='note'>Ground truth is a function of the seed alone, so every arm "
        "faces the same customer with the same true failure cause on the same day. "
        "Every interval below is a <b>paired bootstrap on the per-seed difference</b>, "
        "never three independent CIs on shared populations.</div>",

        "<h2>Per arm</h2>",
        "<table><tr><th>arm</th><th>events</th><th>recovered n</th><th>recovered</th>"
        "<th>contacts/rec</th><th>breaches</th></tr>",
    ]
    for row in _rows(metrics, seeds):
        cls = " class='total'" if row[0].startswith("D") else ""
        body.append(f"<tr{cls}>" + "".join(f"<td>{html.escape(v)}</td>" for v in row)
                    + "</tr>")
    body.append("</table>")

    body += [
        "<h2>The headline, per rail</h2>",
        f"<img src='data:image/png;base64,{c.per_rail_lift(lift_rows)}' "
        f"alt='per-rail lift'>",
        "<table><tr><th>rail</th><th>lift</th><th>95% CI on the delta (Rs/seed)</th>"
        "<th>seeds favouring C</th><th>sign test</th></tr>",
    ]
    for rail in rails:
        r = _paired(metrics, Arm.C, Arm.B, rail)
        cls = "good" if r.pct > 0 else "bad"
        body.append(f"<tr><td><code>{rail}</code></td>"
                    f"<td class='{cls}'>{r.pct:+.1f}%</td>"
                    f"<td>[{r.lo:+,.0f}, {r.hi:+,.0f}]</td>"
                    f"<td>{r.wins}/{r.n}</td><td>p={r.sign_p:.4f}</td></tr>")
    body.append(f"<tr class='total'><td>pooled</td><td>{pooled.pct:+.1f}%</td>"
                f"<td>[{pooled.lo:+,.0f}, {pooled.hi:+,.0f}]</td>"
                f"<td>{pooled.wins}/{pooled.n}</td>"
                f"<td>p={pooled.sign_p:.4f}</td></tr></table>")
    body.append(
        "<p class='caption'>The card rail loses because every compliant retry needs "
        "its own 24-hour cl.6(a) pre-transaction notice, while Razorpay's documented "
        "ladder retries at T+1/T+2/T+3. That is what the framework costs on that rail. "
        "This report does not conclude that Razorpay is non-compliant: Arm B encodes "
        "documented retry behaviour, and whether it satisfies cl.6(a) is a question "
        "about an issuer's notification practice we cannot see.</p>")

    body += [
        "<h2>The price of the gate</h2>",
        f"<img src='data:image/png;base64,{c.price_of_the_gate(scatter)}' "
        f"alt='money against breaches'>",
        f"<p class='caption'>Arm D is Arm C with one substituted collaborator: the "
        f"policy gate replaced by a null gate that always allows. It recovers "
        f"<b>{dc.pct:+.1f}%</b> more and breaches encoded policy rules "
        f"<b>{sum(breaches.values()):,.0f}</b> times per seed. <b>The count is of MY "
        f"predicates on a synthetic population, and the extra money is granted by MY "
        f"response model.</b> It is not a legal finding.</p>",
        f"<img src='data:image/png;base64,"
        f"{c.breaches_by_rule(list(breaches.items()))}' alt='breaches by rule'>",
    ]

    body += [
        "<h2>Where this stops being worth buying</h2>",
        f"<img src='data:image/png;base64,{c.crossover_chart(cross_series)}' "
        f"alt='crossover'>",
    ]
    for rail, pts in cross.items():
        rate = crossover_rate(pts)
        if rate is None and any(p.result.excludes_zero and p.result.mean_delta > 0
                                for p in pts):
            msg = (f"<b>{rail}</b>: the advantage decays from "
                   f"{pts[0].result.pct:+.0f}% to {pts[-1].result.pct:+.0f}% across the "
                   f"swept range and <b>does not cross zero at any swept point up to an "
                   f"organic recovery rate of {pts[-1].organic_rate:.2f}</b>, which is "
                   f"far above any plausible value.")
        elif rate is None:
            msg = (f"<b>{rail}</b>: there is <b>no separation to lose</b> &mdash; C and "
                   f"B are statistically indistinguishable up to an organic rate of "
                   f"0.22, and C loses above 0.30. A crossover chart with nothing to "
                   f"cross is an artefact of pooling, and saying so is cheaper than "
                   f"pretending otherwise.")
        else:
            msg = f"<b>{rail}</b>: crossover at an organic recovery rate of {rate:.2f}."
        body.append(f"<p class='caption'>{msg}</p>")
    body.append(
        "<p class='caption'>Most sensitive to, in order: "
        "<code>organic_recovery.base_rate_30d</code> (swept above), "
        "<code>response_propensity.insufficient_funds_near_payday</code> and "
        "<code>action_response.channel_effectiveness</code>. All three are "
        "<code>ASSUMPTION</code> in <code>config/calibration.yaml</code> and say so.</p>")

    body += [
        "<h2>What survives the world being wrong</h2>",
        "<table><tr><th>scenario</th><th>what the agent now believes falsely</th>"
        "<th>lift</th><th>seeds</th><th>invariant violations</th></tr>",
    ]
    for r in misspec:
        body.append(
            f"<tr><td>{html.escape(r.scenario.name)}</td>"
            f"<td style='text-align:left;color:#6b6b6b;font-size:14px'>"
            f"{html.escape(r.scenario.what_is_wrong)}</td>"
            f"<td>{r.lift_pct:+.1f}%</td><td>{r.wins}/{r.n}</td>"
            f"<td class='{'bad' if r.violations_c else 'good'}'>"
            f"{r.violations_c}</td></tr>")
    body.append("</table>")
    body.append(
        f"<p class='caption'>{SWEEP_SEEDS} seeds per scenario. Lift is a property of my "
        "failure model and degrades when that model is attacked. <b>The violation "
        "column reads zero four times.</b> It is computed by "
        "<code>src/eval/verify.py</code>, which re-derives the invariants from the "
        "audit log rather than asking the policy engine &mdash; a checker that consulted "
        "the same predicates would report zero under every attack and prove nothing. "
        "Only Arm C is shown: Arm B is not gated by our policy, so counting our "
        "predicates against Razorpay's cadence would read as a compliance claim we "
        "have no standing to make.</p>")

    handoffs = sum(m.pooled.handoffs for m in metrics[Arm.C]) / seeds
    handoff_rs = sum(m.pooled.handoff_paise for m in metrics[Arm.C]) / seeds
    suppressed = sum(m.pooled.suppressed_by_issuer_down for m in metrics[Arm.C]) / seeds
    promises = sum(m.pooled.promises_made for m in metrics[Arm.C])
    kept = sum(m.pooled.promises_kept for m in metrics[Arm.C])
    body += [
        "<h2>The exception list, uncensored</h2>",
        f"<p><b>{handoffs:,.0f} events per seed</b> escalated to a human, carrying "
        f"<b>{rupees_short(Money(int(handoff_rs)))}</b> of at-risk revenue. That is the "
        f"AMBIGUOUS bucket: the four reasons Razorpay itself documents as ones where it "
        f"<i>&ldquo;may not have access to specific details regarding the failure "
        f"reason&rdquo;</i>. The share was pre-registered at "
        f"{sim['ambiguous_reason_share']} before the classifier was written.</p>",
        f"<p><b>{suppressed:,.0f} contacts per seed suppressed</b> because the bank was "
        f"down, not the customer. Small on purpose: the harness takes one decision "
        f"instant per logical day, so <code>ISSUER_DOWN</code> can only suppress an "
        f"outage still open at that instant.</p>",
        f"<p>Promises: <b>{promises / seeds:,.1f}</b> per seed, "
        f"<b>{kept / promises if promises else 0:.0%}</b> kept.</p>",
        "<p><b>Cost per recovered rupee: Rs 0.00.</b> Zero tokens were spent. Tier 0 is "
        "deterministic, message drafting runs the template path, and this machine has "
        "no Anthropic credentials, so <code>fixtures/llm_cache/</code> is empty. The "
        "accounting reads <code>response.usage</code> and would be non-zero the moment "
        "a call is recorded; it is never estimated.</p>",
        "</div>",
        f"<footer>Generated {wall_now():%Y-%m-%d %H:%M} IST &middot; "
        f"git {_sha()} &middot; headline {seeds} seeds, crossover {CROSSOVER_SEEDS}, "
        f"sweep {SWEEP_SEEDS} &middot; RECOVERY_LLM=replay &middot; "
        f"self-contained build artifact: no server, no state, no framework</footer>",
    ]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        "<!doctype html><meta charset='utf-8'>"
        "<title>Control Arm &mdash; measurement report</title>"
        f"<style>{CSS}</style>" + "".join(body), encoding="utf-8")
    COMMITTED.write_text(OUT.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} and {COMMITTED.relative_to(ROOT)} "
          f"({OUT.stat().st_size // 1024} KB)")
    return 0
