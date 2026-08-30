"""Generate docs/REGULATIONS.md FROM config/policy.yaml.

Written by a generator rather than by hand for one reason: a hand-maintained
regulations table drifts from the code that enforces it, and the drift is invisible
until someone on a panel checks one row. `tests/unit/test_regulations_doc.py`
regenerates this file and diffs it, so drift is a build failure.

The UNVERIFIED section is part of the deliverable, not an appendix. Anything in it is
barred from the README and from the video.
"""

from __future__ import annotations

from pathlib import Path

from src.core.config import load_policy, load_yaml
from src.core.enums import RuleBasis, RuleName

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "docs" / "REGULATIONS.md"

HEADER = """# REGULATIONS.md

**Generated from `config/policy.yaml` by `src/ui/regdoc.py`. Do not edit by hand.**
`tests/unit/test_regulations_doc.py::test_the_generated_doc_matches_policy_yaml`
regenerates this file and diffs it, so a citation that drifts from the rule that
enforces it is a build failure rather than an embarrassment.

Three bases, and the distinction between them is the whole credibility argument:

| basis | means | must carry | must NOT carry |
|---|---|---|---|
| `REGULATORY` | encodes a real instrument | citation, effective_date, binds | a rationale |
| `PLATFORM` | encodes documented vendor behaviour | a razorpay.com/docs or NPCI URL, confidence | — |
| `BUSINESS` | our own default | a free-text rationale | **any citation** |

A `BUSINESS` rule dressed up with a citation would be our preference wearing the
clothes of law. The schema forbids it and `src/core/config.py` raises on it.
"""

FOOTER = """
---

## Context that is NOT an available behaviour here

- **RBI's Rs 1,00,000 recurring ceiling** for insurance premiums, mutual-fund
  subscriptions and credit-card bill payments (AFA relaxation, e-mandate framework
  cl.8). It is real, and it is **not reachable on a Razorpay rail**: Razorpay
  documents a flat **Rs 15,000** for Cards and UPI recurring with no category
  exception. `RAZORPAY_RECURRING_LIMIT_15K` therefore denies a Rs 50,000 insurance
  mandate, and there is a test named after exactly that case. Conflating the two is
  the most seductive error available in this domain.
- **cl.6(a) binds the ISSUER.** It reaches a merchant-side tool only through cl.10(c):
  *"An acquirer shall ensure compliance with these directions by merchants on-boarded
  by them."* Never describe a merchant debit as "illegal" under 6(a). Say: *"that's an
  issuer obligation, and our acquirer is required under cl.10(c) to make us comply."*
- **cl.11 of RBI/DPSS/2026-27/396 repeals all eight prior e-mandate circulars**
  (2019-2024). Most of the internet still cites DPSS.CO.PD.No.447/2019-20.
- **The e-mandate framework applies to cards / PPI / UPI — NOT NACH or eNACH** (cl.2).
  That is why `PREDEBIT_NOTICE_NOT_MATURE` has an `applies_to_methods` list and why
  the eMandate rail is silent under it.
- **There is no NPCI cap on re-presenting a failed NACH debit.**
  NPCI/2023-24/NACH/001 caps mandate *registration* resubmission only. Our eMandate
  retry count is a **business default** and is labelled as one in
  `config/calibration.yaml`.
- **Arm D's counter is "breaches of encoded policy rules"**, counted by the same
  predicates that assert in CI, on a synthetic population. It is never a legal finding.

## UNVERIFIED

Claims that are **not** on the verified safe list. Nothing here may appear in the
README, in a citation string, or on camera.

- The NPCI UPI AutoPay execution windows (`UPI_AUTOPAY_EXECUTION_WINDOW`) are cited
  at `confidence: REPORTED`. `npci.org.in` returns HTTP 403 to automated fetch and the
  circular PDF has **not** been read. Say **"as reported"** out loud, every time.
- The exact per-lender-class amendment numbers for the 2026 Responsible Business
  Conduct circulars differ by class (Commercial Banks is the Fourth Amendment
  Directions, 2026; NBFCs the Third). Do not state a single amendment number.
- `charge_at` advancing exactly one day per failure is an **inference** from
  observed Razorpay behaviour, not documented behaviour.
"""


def _row(name: RuleName, spec) -> str:
    doc, clause = spec.citation, ""
    if " cl." in spec.citation:
        doc, clause = spec.citation.split(" cl.", 1)
        clause = "cl." + clause
    conf = spec.confidence.value if spec.confidence else "-"
    return (f"| `{name.value}` | {spec.severity} | {spec.basis.value} | "
            f"{doc.strip() or '-'} | {clause or '-'} | {spec.effective_date or '-'} | "
            f"{spec.binds.value} | {conf} | {'on' if spec.enabled else '**off**'} |")


def render() -> str:
    policy = load_policy()
    raw = {r["name"]: r for r in load_yaml("policy.yaml")["rules"]}
    order = sorted(policy, key=lambda n: -policy[n].severity)

    out = [HEADER, "\n## The rules, by severity\n",
           "| rule_id | sev | basis | document | clause | effective_date | binds | conf | enabled |",
           "|---|---|---|---|---|---|---|---|---|"]
    out += [_row(n, policy[n]) for n in order]

    out.append("\n## What each rule actually says\n")
    for n in order:
        spec = policy[n]
        body = (raw[n.value].get("doc") or spec.rationale or "").strip()
        pending = raw[n.value].get("pending_session")
        tag = f"  *(predicate lands in Session {pending})*" if pending else ""
        out.append(f"### `{n.value}` — severity {spec.severity}, {spec.basis.value}{tag}\n")
        if spec.basis is RuleBasis.BUSINESS:
            out.append("**No citation, by schema.** This is our own default.\n")
        else:
            out.append(f"**Citation:** {spec.citation}\n")
            if spec.basis is RuleBasis.REGULATORY:
                out.append(f"**Effective:** {spec.effective_date} · "
                           f"**Binds:** {spec.binds.value}\n")
            else:
                out.append(f"**Confidence:** {spec.confidence.value}\n")
        out.append(body + "\n")
    out.append(FOOTER)
    return "\n".join(out).rstrip() + "\n"


def write() -> int:
    TARGET.write_text(render(), encoding="utf-8")
    print(f"wrote {TARGET.relative_to(ROOT)} ({len(load_policy())} rules)")
    return 0


if __name__ == "__main__":
    raise SystemExit(write())
