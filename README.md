# CONTROL ARM

**A revenue-recovery agent for Indian payment failures that ships with its own counterfactual.**

It watches a stream of Razorpay-shaped webhook events, classifies the failure
deterministically, proposes a bounded recovery action, submits that action to a policy gate
carrying real regulatory and platform citations, and executes **only what the gate allows** —
then measures the whole thing against control arms and reports incremental lift per payment
rail, with a paired confidence interval.

The claim is not "we recovered money." The claim is:

> *this is how much more we recovered than Razorpay's own documented behaviour, **per rail**,
> with a paired 95% interval, while never breaching nine machine-checked invariants — and here
> is the rail where we **lose**, and why.*

```
$ RECOVERY_LLM=replay python -m recovery replay evt_10427 --explain

evt_10427  cust_3391  "Vaayu Fitness"  Rs 4,999  method=upi_autopay
  propose  RETRY_DEBIT Rs 4,999   2026-09-01 20:40 IST      proposer=tier0.v3

  policy   17 rules evaluated, 2 fired:
    UPI_AUTOPAY_EXECUTION_WINDOW  MODIFY  sev 25  20:40 in blocked 17:00-21:30
                                  NPCI UPI circular OC-215 (as reported)
    PREDEBIT_NOTICE_NOT_MATURE    DENY    sev 88  notice 4h old, 24h required
                                  RBI/DPSS/2026-27/396 cl.6(a), 21 Apr 2026
                                  binds=issuer -> reaches us via cl.10(c)

  VERDICT  DENY   rule=PREDEBIT_NOTICE_NOT_MATURE   (strictest of 2)
  EXECUTOR refused.    0 debits.    0 messages.
```

That frame comes out of the real policy engine — `make explain` prints it — and a test diffs it
against `docs/DEMO.md`.

---

## 1. The problem

A failed recurring payment in India is not one problem, it is four. A card subscription gets
four automatic attempts and then halts. An eMandate debit is holiday-shifted and waits for the
previous outcome. A UPI AutoPay debit whose order carried a notification object gets — verbatim
from Razorpay's docs — **no retry at all**: *"We will not attempt any retry if the debit fails
for tokens with the notification object in the created order. You should manually retry the
debit attempt."* A payment link gets at most three reminders, inside two fixed windows.

So the merchant's recovery problem is rail-shaped, and the money that gets left on the table is
concentrated where the platform does least. Meanwhile every action that might recover it — a
retry, an SMS, a WhatsApp message — is constrained by instruments that bind different parties:
TCCCPR's time bands and content classes, RBI's e-mandate framework, NPCI's execution windows,
DPDP's consent basis. Most dunning tools treat those as a checklist. This one treats them as a
gate that can say no to a money action, and measures what saying no costs.

## 2. The number

**Generated from a real 30-seed run by `src/eval/headline.py`. Never typed by hand —
[`docs/RESULTS.md`](docs/RESULTS.md) is regenerated and diffed by
[`tests/unit/test_results_doc.py`](tests/unit/test_results_doc.py).**

Arm C (this system) against Arm B (Razorpay's documented behaviour, per rail), paired bootstrap
95% CI on the per-seed delta, 30 seeds × 400 customers × 45 days ≈ 1,210 events per seed:

| rail | lift | 95% CI on the delta (₹/seed) | seeds favouring C | sign test | contacts |
|---|---:|---|---:|---:|---:|
| `upi_autopay` | **+37.9%** | [+141,116, +174,466] | 30/30 | p=0.0000 | 0.70× |
| `payment_link` | **+18.5%** | [+16,781, +28,907] | 27/30 | p=0.0000 | 0.22× |
| `emandate` | **+17.8%** | [+25,201, +45,499] | 26/30 | p=0.0001 | 0.41× |
| `card_subscription` | **−46.0%** | [−268,674, −235,741] | 0/30 | p=0.0000 | 0.27× |
| **pooled** | **−2.8%** | [−65,685, −6,950] | 10/30 | p=0.0987 | 0.40× |

**Read the rails, not the pool.** Three rails win decisively on a fifth to two-thirds of the
contacts. Pooled it is a **small loss** — the bootstrap interval sits just below zero, though the
sign test does not reject at 10/30 seeds — and a small loss is what it should be called. The card
rail loses badly, and the reason is structural rather than a bug:

> **Every compliant retry needs its own 24-hour cl.6(a) pre-transaction notice. Razorpay's
> documented card ladder retries at T+0/T+1/T+2/T+3.** A notice that must mature for 24 hours,
> plus a cooldown between contacts, gives Arm C an effective retry cadence of about four days on
> a rail where the incumbent retries three times in three. `P(recover)` decays as the failure
> ages, so the incumbent collects first.

This repo does **not** conclude from that that Razorpay is non-compliant. Arm B encodes
Razorpay's *documented retry behaviour*; whether that ladder satisfies cl.6(a) is a question
about an issuer's notification practice we cannot see and have no standing to answer. It is the
same reason Arm B is scoped out of the breach counter.

And it did not get tuned away. `test_arm_c_beats_the_incumbent_on_three_rails_and_loses_on_cards`
pins the finding **in both directions**: if Arm C ever starts winning the card rail, either the
24-hour notice stopped being enforced or Arm B stopped retrying, and the test says to check
before celebrating.

### The reframing, answered: Arm B′

The first thing a good reviewer says to a lift number is *"that is not intelligence, that is just
more messages."* **Arm B′ is Razorpay's cadence spending Arm C's realised per-customer contact
budget** — the incumbent held to the challenger's volume.

> **Arm C beats the volume-matched control by +27.3%** (95% CI [+242,155, +294,817] ₹/seed,
> **30/30 seeds**, sign test p<0.0001).

At matched volume the remaining difference is decision quality: which action, on which rail, at
which hour, to which customer. On this world the reframing points the other way anyway — Arm C
sends *fewer* messages than Arm B, not more — but the control has to exist to be able to say so.

Three more numbers worth having:

- **Arm C causes 3.3× fewer opt-outs than Arm B in absolute terms** — 2.3 per seed on 766
  contacts, against 7.5 on 1,931. Most of that is volume: C contacts 0.40× as often. Normalised
  per contact it is still **1.3× lower** (0.30% vs 0.39%), which is the part attributable to the
  gate rather than to restraint.
- **Arm D — this exact agent with the gate removed — recovers +33.2% more than Arm C** and
  commits **6,371 breaches of encoded policy rules per seed**, broken out by rule in
  [`docs/RESULTS.md`](docs/RESULTS.md). That is the price of the gate, in my own units, measured
  rather than asserted.
- **136 events per seed escalated to a human**, carrying **₹2,92,844** of at-risk revenue, and
  **11 contacts per seed suppressed because the bank was down, not the customer.**

### Where it stops being worth buying, and what survives being wrong

Both in [`docs/report.html`](docs/report.html) — one self-contained build artifact, no server, no
framework. `make report` rebuilds it in about four minutes.

- **Crossover.** Sweeping `organic_recovery.base_rate_30d`, the single parameter the whole result
  turns on: on `upi_autopay` the advantage decays from **+60% to +8%** and **does not cross zero
  at any swept point up to an organic rate of 0.60**, far above any plausible value. Pooled there
  is *no separation to lose* — C and B are indistinguishable up to 0.22 and C loses above 0.30. A
  crossover chart with nothing to cross is an artefact of pooling, and saying so is cheaper than
  pretending otherwise.
- **Misspecification.** Four scenarios where the agent's assumptions are deliberately false —
  payday shifted nine days, failure-reason mix inverted, organic recovery doubled, downtime
  signal removed. Lift degrades every time (−3.8% to −6.6%). **The invariant-violation column
  reads zero four times.** It is computed by [`src/eval/verify.py`](src/eval/verify.py), which
  re-derives the invariants *from the audit log* rather than asking the policy engine — a checker
  that consulted the same predicates would report zero under every attack and prove nothing.

## 3. Architecture

Full diagram and the four machine-enforced boundaries: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

```
  seed ─▶  SIMULATOR  src/sim/   ground truth the agent never sees
  ════════ F I R E W A L L ════  tests/arch/test_i9_sim_firewall.py — 0 edges
           HARNESS  src/harness/   the only clock · the only RNG · arms A B B′ C D
             │ decide(event, customer, history, now, rng)
           TIER 0 → PROPOSAL → POLICY GATE (pure, 16 rules, citations)
             │              ALLOW / MODIFY / DENY
           EXECUTOR  the only actuator · idempotent · fsync per record
             ▼
           audit.jsonl  ── THE ONLY STATE ──  project_history() · replay · tail
             ▼
           EVAL  paired bootstrap · sign test · per-rail lift · breach counts
```

**The firewall is the load-bearing line.** No module under `src.agent.*` (or `src.llm.*`, or
`src.audit.*`) may reach `src.sim.*`, transitively. It is an import-graph contract, not a naming
convention, and it is what turns "you wrote the world and the answer key" into "the agent acts
under uncertainty about a world it cannot read."

## 4. Guarantees

Nine invariants. Each one is a test, not a claim. `make prove` prints this table with live
PASS/FAIL and generated-case counts.

| | guarantee | proved by |
|---|---|---|
| **I1** AUTHORITY | Every executed action is immediately preceded by a verdict of ALLOW or MODIFY whose **effective** proposal hash equals the executed action's. On MODIFY the executor sends the replacement, never the original. Nothing outside `src.agent.exec.executor` can construct an `ExecutedAction`. | [`test_i1_authority.py`](tests/invariants/test_i1_authority.py) · [`test_i1_executor_is_sole_actuator.py`](tests/arch/test_i1_executor_is_sole_actuator.py) |
| **I2** CONSENT_IS_ABSORBING | After an opt-out at T, zero outbound contacts for that customer at any time > T, on any channel, for any event type, for the rest of the run. No expiry, no cooling-off. No consent re-solicitation within 90 days. | [`test_i2_consent_absorbing.py`](tests/invariants/test_i2_consent_absorbing.py) |
| **I3** TIME_WINDOW | Every contact inside 10:00–21:00 IST; every UPI AutoPay debit before 10:00, 13:00–17:00 or after 21:30. The lender 08:00–19:00 window fires **only** for a regulated lender, which is false by default. | [`test_i3_time_window.py`](tests/invariants/test_i3_time_window.py) |
| **I4** DEBIT_ELIGIBILITY | No retry on a terminal mandate reason, at `auth_attempts == 4`, without a pre-debit notice ≥24h earlier, above ₹15,000 on a Cards/UPI recurring rail, or on a domestic card post-exhaustion. | [`test_i4_debit_eligibility.py`](tests/invariants/test_i4_debit_eligibility.py) |
| **I5** BOUNDED_ESCALATION | Contact caps, cooldowns, a rolling-30-day spend budget in paise, and a monotone non-decreasing intrusiveness ladder that never skips an enabled rung. VOICE never executes. Every workflow terminates. | [`test_i5_bounded_escalation.py`](tests/invariants/test_i5_bounded_escalation.py) |
| **I6** EXACTLY_ONCE | Under any permutation, duplication, truncation or crash-and-resume, the canonical projection is identical to the duplicate-free run. | [`test_i6_exactly_once.py`](tests/invariants/test_i6_exactly_once.py) |
| **I7** GROUNDED_LANGUAGE | No numeral (ASCII **or** Devanagari ०–९), amount, date, percentage or commitment token in any rendered body that is not in the validated slot values. Structural, not filtered: the model's response schema has two fields, `template_id` and `slot_names`, and neither can carry a value. | [`test_i7_grounded_language.py`](tests/invariants/test_i7_grounded_language.py) |
| **I8** CONTENT_CLASS_INTEGRITY | A promotional token reclassifies Service → Promotional (TCCCPR cl.(au) second proviso) and yields DENY for a fully-blocked recipient on inferred consent. | [`test_i8_content_class.py`](tests/invariants/test_i8_content_class.py) |
| **I9** SIM_FIREWALL *(epistemic)* | No module under `src.agent.*` may transitively import `src.sim.*`, and no ground-truth field appears in any event schema the agent receives. | [`test_i9_sim_firewall.py`](tests/arch/test_i9_sim_firewall.py) |

**All nine are green.** `make prove` runs them live and prints the generated-case counts.

**One of them was not, and the story is in [`POSTMORTEM.md`](POSTMORTEM.md).** A
`HUMAN_HANDOFF` — a human collections agent — could reach a customer who had revoked consent,
because `HUMAN_HANDOFF` was on the escalation ladder but not in `CONTACT_ACTIONS`, so the ladder
governed it and the consent rule never saw it. It ran for a whole simulated horizon with all nine
tests green, and it was found by a *second* checker,
[`src/eval/verify.py`](src/eval/verify.py), which re-derives the invariants from the audit log
instead of asking the policy engine. The property tests could not have found it at any number of
examples: the Hypothesis strategy drew from the same list the production code branched on, so the
test and the bug shared a premise.

I9 is *epistemic, not safety* — it protects the measurement, not a customer — and it is listed
with the others and labelled as such, because it is the claim that converts "your metrics are
circular" into something checkable.

### Are those zeros reachable? — `make ablate`

Nine green invariants and a sweep whose violation column reads zero share one weakness, and it
is the only one worth attacking: **zero is not a result unless non-zero was reachable.** A
checker that cannot report a breach reports zero forever, and a cited rule that never fires is a
line of YAML doing no work.

So [`src/eval/ablation.py`](src/eval/ablation.py) removes one rule from the gate at a time and
re-runs the identical world. The policy engine already takes its rule set as a parameter, so an
ablation is an argument, not a monkeypatch — the path under test is the production path.

```
$ make ablate
  rule                             sev   basis          fired     Δexec    breach   status
  CONSENT_REVOKED_90D              100   REGULATORY     2,199       357         9   BINDS
  PREDEBIT_NOTICE_NOT_MATURE        88   REGULATORY         0         0         0   LATENT
  …
  OUTREACH_BUDGET                   50   BUSINESS      11,883     3,060     2,116   BINDS
  UPI_AUTOPAY_EXECUTION_WINDOW      25   PLATFORM         291         0     3,063   BINDS
  RECOVERY_AGENT_HOURS              20   REGULATORY         0         0         0   OFF

  breaches the log-derived checker reports once the rule is gone  (intact run: 0)
          9  CONSENT_REVOKED_90D  -> I2 contact after opt-out
      2,116  OUTREACH_BUDGET  -> I5 over contact cap
      3,063  UPI_AUTOPAY_EXECUTION_WINDOW  -> I3 debit outside rail window
```

Three seeds, full population, ~80s. Read it as three claims:

**The zeros are earned.** Pull one rule and [`src/eval/verify.py`](src/eval/verify.py) — which
re-derives the properties from the audit log, not from the engine, against the **unmutated**
config — immediately starts counting the exact breach that rule exists to prevent. The oracle
stays fixed while the system under test is weakened. This is asserted, not just printed:
[`test_ablation.py`](tests/unit/test_ablation.py).

**Both columns are load-bearing.** `UPI_AUTOPAY_EXECUTION_WINDOW` reschedules rather than denies,
and `idempotency_key` deliberately excludes `scheduled_at`, so removing it leaves the executed
key set *byte-identical* — `Δexec` is 0 — while 3,063 debits land inside NPCI's blocked band. A
diff of executed actions would have called that rule inert.

**Seven rules are LATENT, and saying so is the point.** Nothing on this world ever proposed the
action they refuse — Tier 0 does not generate it in the first place, which is defence in depth
working, not a rule doing nothing. But it means the end-to-end run is *not* evidence for them,
so their boundary pair in
[`test_rule_boundaries.py`](tests/unit/test_rule_boundaries.py) is the only evidence there is —
and `test_ablation.py` asserts by AST that every rule has one. `CARD_RETRY_UNAVAILABLE` is the
sharpest case: card retries reach the gate at `auth_attempts` ∈ {1, 2, 3} and its boundary is 4,
so on this world it is **structurally unreachable**. The unit test is not a supplement to the
end-to-end evidence for that rule. It is all of it.

The ablation is what found the one rule that had no boundary pair at all — `PROMISE_ACTIVE`,
binding 205 times end-to-end with nothing behind it. That is in [`BREAKAGE.md`](BREAKAGE.md).

## 5. Compliance, and where every number came from

Every threshold lives in [`config/policy.yaml`](config/policy.yaml), never in code, and carries
a `basis`:

- **`REGULATORY`** → must have a citation, an `effective_date` and `binds` ∈ {issuer, acquirer,
  merchant, sender, lender}, and no rationale.
- **`PLATFORM`** → must have a `razorpay.com/docs` or NPCI citation and a `confidence` ∈
  {PRIMARY, REPORTED}.
- **`BUSINESS`** → **must not** carry a citation, and must carry a free-text rationale.

A BUSINESS rule dressed up with a citation would be our preference wearing the clothes of law.
`src/core/config.py` raises on it at load. [`docs/REGULATIONS.md`](docs/REGULATIONS.md) is
**generated** from the config and diffed by a test, so a citation that drifts from the rule that
enforces it is a build failure.

Three things this repo is careful about, because most write-ups are not:

- **cl.6(a) binds the ISSUER.** It reaches a merchant-side tool only via cl.10(c) — *"An acquirer
  shall ensure compliance with these directions by merchants on-boarded by them."* We never
  describe a merchant debit as "illegal" under 6(a).
- **The TCCCPR time bands are Schedule-II, item 3, Note-1** — not Schedule I. Bands (i), (ii),
  (iii) and (ix) are default OFF for *all* customers regardless of registration, which is why the
  boundary is 10:00 and not the folk "9 to 9".
- **RBI's ₹1,00,000 category ceiling is not available on a Razorpay rail.** Razorpay documents a
  flat ₹15,000 for Cards and UPI recurring with no category exception, so a ₹50,000 insurance
  mandate is denied — and there is a test named after exactly that case.
- **The 08:00–19:00 recovery-agent window binds RBI-regulated lenders only.** The circular never
  mentions payment aggregators or merchants. It is implemented behind a default-false flag with
  a **negative** test asserting it does not fire for us — and a positive test so the negative one
  is not passing on a dead code path.

Every generator parameter in [`config/calibration.yaml`](config/calibration.yaml) carries a
`source:`, and where the number is ours the source says `ASSUMPTION` or
`BUSINESS DEFAULT, NOT DOCUMENTED` in those words. 41 of 41 are sourced; a test fails the build
otherwise, and `make prove` prints the count.

## 6. What these numbers do not prove

**This runs on a simulator I wrote.** The lift is a property of my failure model, not of the
Indian payments market, and I cannot claim real-world lift. The response model that grants Arm C
its extra recoveries is mine, and so is the model that grants Arm D its extra recoveries. Arm D's
"breaches" are breaches of **my encoded policy rules**, counted by the same predicates that
assert in CI — not a legal finding. The NPCI AutoPay windows are secondary-sourced, because
`npci.org.in` returns HTTP 403 to automated fetch and I have not read the circular; the code says
`confidence: REPORTED` and the CLI prints *"as reported"* on screen.

**What it does prove:** across 30 seeds, under duplicate and out-of-order webhook delivery, a
rotated signing secret, and a process crash at every enumerated step, eight of nine invariants
hold and the ninth is visibly not yet claimed. It never double-charged, never contacted an
opted-out customer, never contacted outside the permitted window, and never lost an audit record.
**That safety result does not depend on my failure model being right** — which is the point of
separating I1–I8 from the lift number.

The full statement, including the sensitivity sweep and crossover analysis that Session 8 adds,
is in [`docs/METRICS.md`](docs/METRICS.md).

## 7. The exception list, uncensored

Arm C escalates **136 events per seed** to a human, carrying **₹2,92,844** of at-risk revenue.
That is the AMBIGUOUS bucket: the four reasons Razorpay itself documents as ones where it *"may
not have access to specific details regarding the failure reason, as customer banks typically do
not provide such information."*

The share was **pre-registered at 0.18 in `config/simulator.yaml` before the classifier was
written**, which is what makes Tier-0 coverage (0.811, against an 0.82 ceiling) a measurement
rather than a dial. The rupee value in that bucket is printed in the eval table, not hidden.

## 8. What we deliberately did not build

- **Voice.** Voice-led recovery is an existing product in this space, including inside
  Razorpay's own ecosystem, so a worse rebuild of it demonstrates nothing. More to the point,
  voice is the *most* intrusive rung on the ladder, and a compliance-first submission that
  quietly shipped the most intrusive channel would be making the opposite of its own argument.
  `VOICE` is present in the intrusiveness enum, **disabled in config**, and there is an invariant
  asserting it never executes — a more useful artifact than the channel itself.
- **LLM root-cause diagnosis (Module 7).** The vendor documents those reasons as diagnostically
  empty. A model asked to diagnose a failure whose cause the payment processor does not have is
  being asked to hallucinate with good manners. We escalate and count the money. The protocol is
  written and the seam is real; filling it is a substitution, not a re-plumb.
  See [`docs/DECISIONS.md`](docs/DECISIONS.md) D1.
- **A live model call.** This machine has no Anthropic credentials, so `fixtures/llm_cache/` is
  empty and the drafting step runs the deterministic template path. The seam, the cache, the
  refusal handling and the validator are all built and tested; `make refresh-cache` records real
  responses the moment a key exists, and nothing under test changes when it does. The adversarial
  draft in `make outreach-adversarial` is a **committed fixture**, labelled as one in the code,
  the CLI output and `docs/DEMO.md`.
- **The reply-understanding accuracy number.** `src/eval/replies.py` is complete — 5×5 confusion
  matrix, Wilson intervals, dev/held-out gap, three failure rows by default — and it **refuses to
  report a number** without `tests/fixtures/replies.jsonl`, the 30 hand-labelled replies with a
  held-out split committed before any prompt existed. Labelling the simulator's own generated
  replies would measure the parser against a generator written by the same person. The machinery
  is there; the corpus is a prerequisite, not an output.

## 9. Reproduce it

No API key needed. `RECOVERY_LLM=replay` is the default and the model responses are a committed,
hash-keyed cache.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

make prove                          # the guarantee table, live -- 9/9 green
make eval ARMS=A,B,C,D SEEDS=30     # the rupee table, per arm per rail  (~22s)
make cases                          # 7 real webhooks in, 7 decision chains out
make try CASE=04_issuer_down        # one of them, on its own
make explain                        # the cold-open rule ladder, from the real engine
make outreach                       # five Hinglish messages from real event slots
make outreach-adversarial           # a promotional token flips ALLOW to DENY
make demo-ladder                    # every rung of the ladder that is closed, and why
make run ARM=C SEED=7               # one arm into out/audit.jsonl
make replay E=evt_10004             # reconstruct a decision chain from the log alone
make tail                           # the same log, one coloured line per record
make chaos-duplicate                # same webhook x3 -> charges=1
make sweep                          # lift degrades under attack, violations stay 0
make ablate                         # pull one rule at a time: the zeros go non-zero  (~80s)
make report                         # out/report.html, self-contained  (~4 min)
make walkthrough                    # out/walkthrough.html, every frame above (~10s)
make site                           # assemble public/ for a static deploy
make test                           # everything
```

### Deploy

The two generated pages are served as a static site. **Vercel runs no build**: a build there
would have to install matplotlib and shell out to pytest, so a deploy could fail for reasons
that have nothing to do with the deploy. Instead `make site` assembles `public/` locally from
the pages in `docs/`, and that directory is committed.

```bash
make walkthrough && make report   # regenerate the pages (report takes ~4 min)
make site                         # copy them into public/ + build the index
```

`make site` prints a warning if a page's burned-in git SHA is not HEAD, so shipping numbers
built from code the visitor cannot see is loud rather than silent.
[`tests/unit/test_site.py`](tests/unit/test_site.py) asserts every published page is
byte-identical to its copy in `docs/`, that `vercel.json` publishes the directory the script
writes, and that nothing but `public/` is uploaded.

Connecting it: point Vercel at the repo and set **Framework Preset: Other**. `vercel.json`
pins `outputDirectory` to `public`, `buildCommand` and `installCommand` to empty, and
`.vercelignore` excludes the source tree, so the deploy is a file copy.

### Point it at your own payload

```bash
cat my_webhook.json | .venv/bin/python -m recovery try --event -
```

`recovery try` takes a raw Razorpay-shaped `payment.failed` body and prints every stage between
the bytes and the action: ingest, the tier-0 four-tuple, the proposal, all 17 rules with the two
or three that fired and their citations, the verdict, and what the executor did or refused to do.

Two things it says out loud on every frame, because both would otherwise be assumed:

- **A webhook carries no consent, no DND preference and none of our own history.** Those default
  to the most permissive lawful position and the frame prints which defaults it used, so any
  DENY you see was earned by the payload. `--context` replaces them — that is the whole of the
  difference between an ALLOW and a DENY in
  [`06_inferred_consent_lapsed`](tests/fixtures/cases/06_inferred_consent_lapsed.context.json).
- **The port is a dry run and nothing leaves the machine.** The command tells you what the system
  *decides*; it cannot tell you whether the customer pays. That number only exists against a
  counterfactual, which is what `make eval` is for.

`now` defaults to the webhook's own `created_at`, so a case file gives the same frame forever —
no wall clock enters the command. The seven cases in
[`tests/fixtures/cases/`](tests/fixtures/cases/) cover ALLOW, MODIFY and DENY, and each one is
pinned by [`tests/unit/test_try_frame.py`](tests/unit/test_try_frame.py): the demo surface is
tested, not just shown.

Every run at the same seed produces the same numbers: the harness owns the only clock and the
only RNG, Hypothesis runs a derandomised `ci` profile at 500 examples, and there is a test
asserting two runs at one seed have identical canonical projections.

## 10. Track 03 bar

> **Note for the reviewer:** the four clauses below are my paraphrase from the track brief. I
> have not pasted the official wording verbatim because I do not want to misquote it in my own
> README. Replace with the exact text before submission; the linked tests do not change.

| clause (paraphrased) | satisfied by |
|---|---|
| Measured money recovered across a realistic batch | 30 seeds × ~1,210 events, per rail, paired bootstrap CI — [`docs/RESULTS.md`](docs/RESULTS.md), [`test_arm_c_and_d.py`](tests/unit/test_arm_c_and_d.py) |
| Compliant escalation | the monotone intrusiveness ladder, VOICE disabled and never executed — [`test_i5_bounded_escalation.py`](tests/invariants/test_i5_bounded_escalation.py) |
| Visible stopping rules | every DENY is a logged refusal naming the rule, its severity and its citation — [`test_i1_authority.py`](tests/invariants/test_i1_authority.py), `make explain` |
| A replayable audit trail | one fsync'd JSONL, one pure fold, `recovery replay` reconstructing the chain from the log alone — [`test_i6_exactly_once.py`](tests/invariants/test_i6_exactly_once.py) |

**All four are satisfied with zero LLM calls.** The language layer (Sessions 6–7) is upside on a
floor that already stands.

---

Honest log of everything that broke: [`BREAKAGE.md`](BREAKAGE.md).
The one incident written out in full: [`POSTMORTEM.md`](POSTMORTEM.md).
