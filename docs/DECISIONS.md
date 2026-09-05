# DECISIONS.md

Decisions that cost something, with the thing they cost. A decision without a cost recorded
next to it is not a decision, it is a preference.

---

## D1 — Module 7 (LLM root-cause diagnosis) ships as a STUB. Deliberate cut.

**Decision.** `src/agent/diagnose/` is a protocol plus a deterministic passthrough. Events that
Tier 0 cannot classify — the four documented AMBIGUOUS reasons — go to `HUMAN_HANDOFF`, and the
rupee value sitting in that bucket is **reported in the eval table**, not hidden.

**Why.** The AMBIGUOUS bucket exists because *Razorpay itself* says it "may not have access to
specific details regarding the failure reason" for `payment_failed` and `card_declined`. A model
asked to diagnose a failure whose cause the payment processor does not know is being asked to
hallucinate with good manners. The honest output is an escalation with a rupee figure attached.

**Cost.** Tier-0 coverage is capped at roughly `1 - ambiguous_reason_share`, pre-registered at
0.18 in `config/simulator.yaml` **before the classifier was written**. So the ceiling is ~82%
and the eval table shows the gap rather than closing it with a guess.

**What would change this.** A real merchant's labelled failure corpus. Not a simulator I wrote.

---

## D2 — The five arms, defined before any of them was run.

| Arm | Decider | Policy gate | What it is for |
|---|---|---|---|
| **A** | returns `[]`, always | n/a | organic recovery — the counterfactual |
| **B** | Razorpay's documented native behaviour, **per rail** | n/a | the incumbent |
| **B'** | Razorpay cadence, spending Arm C's *realised* contact budget | n/a | volume-matched control |
| **C** | Tier-0 -> proposal -> (language) -> gate | **real** | the system |
| **D** | *byte-identical decider to C* | `NullPolicy` (always ALLOW) | the price of the gate |

**The load-bearing definition is B.** Arm B is not a strawman retry loop; it is rail-dependent,
because Razorpay's own behaviour is rail-dependent:

- **card_subscription** — 4 attempts at T+0/T+1/T+2/T+3, `subscription.pending` between
  attempts, then `halted`; templated English email *and* SMS at Charge Failed and at Halted.
- **emandate** — holiday-shifted (charge at T-1 if T is a holiday, T-3 if both T and T-1 are),
  and the next retry only fires once the previous payment's outcome is known.
- **upi_autopay WITH the notification object on the order** — **zero** platform retries.
  Verbatim: *"We will not attempt any retry if the debit fails for tokens with the notification
  object in the created order."* Only the lifecycle notifications fire.
- **payment_link** — reminders capped at 3, sent only 11:00-12:00 and 15:00-17:00.

Every chart axis says **"Razorpay default"** with the per-rail behaviour named underneath.
Averaging the rails would hide exactly where the system does and does not earn its place.

**Cost.** Arm B is four separate behaviours to build and test instead of one. It is the reason
the per-rail table exists, and the reason the headline number is defensible.

**Arm B is scoped OUT of the `invariant violations` counter,** with a stated reason: Razorpay's
lifecycle notifications fire on the platform's clock, not ours. Counting them as *our* breaches
would be dishonest in one direction; calling Razorpay's shipped product non-compliant would be
dishonest in the other.

---

## D3 — `tick_time` is 20:40 IST.

**Decision.** The harness day loop takes **one decision instant per logical day**, at 20:40 IST,
set in `config/run.yaml`. Proposals carry their own `scheduled_at`, which is what the window
rules are evaluated against — quiet hours constrain when a message is *sent*, not when a
decision is *taken*.

**Why that number.** At 20:40 a UPI AutoPay debit falls inside NPCI's blocked 17:00-21:30 band
and a contact falls inside TCCCPR's permitted 10:00-21:00 band. That is precisely the cold-open
frame: the debit gets MODIFY-rescheduled and the notice goes out the same evening. The demo is
therefore a *real run*, not a fixture that happens to look like one.

**Cost.** One tick per day means the system cannot react within a day. Every arm has the same
constraint, so the paired comparison is unaffected — but "sub-hour reaction" is not a claim this
repo may make.

---

## D4 — Build order inside a session-per-module plan: the executor exists from Session 1.

**Decision.** `src/agent/exec/executor.py` is created in Session 1, not Session 3, because
`ExecutedAction` is structurally unconstructible anywhere else and Arms A and B still have to
*do* things to be measured. Session 1's executor is thin: verdict-gated, port-driven, writes
records to an in-memory sink. Session 3 adds idempotency dedupe, the fsync'd JSONL sink,
`project_history` and `recovery replay`.

**Why.** The alternative was letting the harness construct `ExecutedAction` "just for the
baseline arms", which would have put a hole in I1 on day one and papered it over later. A gate
with a documented exception is not a gate.

**Cost.** Arms A and B run through a `NullPolicy` in Session 1 — which is not a shortcut but the
correct model: A and B are *baselines*, not gated agents, and the plan's arm table already says
their policy column is "n/a". Arm D reuses that same `NullPolicy` in Session 4 as its
measurement instrument.

---

## D5 — Audit sink is a port with two implementations.

**Decision.** `AuditSink` is a protocol. `MemorySink` (Session 1) and `JsonlSink` (Session 3,
append-only, fsync per record) implement it. Metrics fold over the record stream either way.

**Why.** "There is exactly one source of state and it is `audit.jsonl`" is a claim about the
*shape* of state, not about the filesystem. Keeping it a port meant Session 1 could run 30 seeds
x 5 arms in memory, and Session 3 could swap in durability without touching a single caller.
"All I/O behind ports" is a CLAUDE.md rule; this is the first place it paid.

**Cost.** One extra indirection, and a rule that the fold must never read a sink-specific field.

---

## D6 — ablation measures whether a rule BINDS, not why it does not.

**Decision.** `make ablate` removes one rule at a time and reports three measured numbers —
`fired` from the intact run's verdicts, `Δexec` from the executed idempotency keys, and `breach`
from `src/eval/verify.py` reading the log against the unmutated config. It classifies each rule
BINDS / LATENT / MASKED / OFF and stops there. It does **not** attempt to explain why a latent
rule is latent.

**Why.** The explanation is the expensive part and the part I would get wrong. "Tier 0 never
proposes the action" is true for `TCCCPR_TIME_BAND` — of 19,932 outreach proposals across seeds
1–3, **zero** were scheduled outside 10:00–21:00 — and it is *not* the reason for
`CARD_RETRY_UNAVAILABLE`, where card-subscription retries reach the gate at `auth_attempts` ∈
{1, 2, 3} against a boundary of 4, so the case closes before the fourth attempt ever exists.
Writing one sentence that covers both would have been wrong about one of them. A table of
measured facts with seven honest LATENT rows is worth more than a table of eight confident
explanations with one fabricated.

**Cost.** The reader has to do the last step themselves, and "LATENT" looks weaker on a slide
than a reason would. Accepted: every number in that table survives being asked where it came
from, which is the only property that matters when someone is trying to break it.

**What would change this.** A per-rule precondition probe over the world — for each rule, how
often its triggering condition occurs in the generated stream at all. That splits LATENT into
"the proposer prevented it" and "the world never generated it", which are genuinely different
findings. It is seventeen bespoke predicates and seventeen chances to be wrong, so it is not
here.

**MASKED is reported and never asserted.** A rule that fires and still changes nothing is
shadowed by a higher-severity rule. That is worth seeing, but it moves legitimately with world
size — `ISSUER_DOWN` is MASKED on a 100-customer slice and BINDS on the full population — so
asserting it empty would turn a config or population change into a red CI that teaches nothing.
Same reasoning that kept "Tier-0 coverage ≥ 70%" out of the invariant set.

