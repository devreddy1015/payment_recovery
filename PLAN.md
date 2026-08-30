# CONTROL ARM

**A revenue-recovery agent that ships with its own counterfactual.**

> Watch a money action get told no by a named RBI clause, get rebooked into a permitted
> window, and get paid — then I'll show you the 1,200-event batch where I measured what
> that gate costs, per payment rail, against Razorpay's own documented behaviour, and the
> organic-recovery rate above which you should not buy this.

---

## 0. What survives from the original plan, unchanged, and why

Five things in the original eight-session plan are genuinely excellent and are load-bearing
here. They are not diluted, re-derived or "improved". They are the spine.

1. **The A/B/C counterfactual arms.** Holdout-based incremental measurement is the literal
   industry-standard method for failed-payment recovery — vendors split traffic and report
   uplift because "subscribers who self-retry were never true wins". Under 2% of this
   applicant field will have a control arm. This is the wedge and everything else is
   subordinate to it. (Extended here to A/B/B′/C/D, not replaced.)

2. **The property-tested policy gate.** Pure rule functions, each individually testable,
   thresholds in config not code, DENY > MODIFY > ALLOW, and hypothesis generating
   sequences of proposals across random customers and dates. The original's instruction —
   *"the policy must not depend on the world being merciful"* — is the single best sentence
   in the document and goes into CLAUDE.md verbatim.

3. **"What these numbers do not prove."** Kept as a README section AND as a 30-second video
   beat, delivered slower than everything else, ending on the crossover point with no
   recovery sentence after it. This is the highest-status thirty seconds available in a
   five-minute pitch and it is only available to someone who computed the crossover.

4. **Slot-constrained outreach generation that cannot invent an amount.** A template grammar
   where the model fills named slots only, validated against an allowed-slot schema,
   adversarially fuzzed. This is invariant I7. It is the concrete answer to "what stops your
   agent hallucinating a discount", and it is what makes the promotional-contamination beat
   possible at all.

5. **The deterministic idempotent executor with an append-only audit log and `replay
   <event_id>`.** Razorpay's published bar for money tracks says every money action must be
   *explainable, bounded and gated*. Everyone will have a JSONL file. Almost nobody will have
   the command that turns it back into an explanation.

Also preserved: the daily-discipline ritual at the end of every session, and BREAKAGE.md —
promoted, because the submission form asks "what broke and how you got out", so it is a
graded field, not hygiene.

---

## 1. Decisive calls

These are calls, not compromises. Each one closes a fatal flaw that killed a competing design.

**CALL 1 — The hero rail is UPI AutoPay *with the notification object on the order*.**
Razorpay's docs say verbatim: *"We will not attempt any retry if the debit fails for tokens
with the notification object in the created order. You should manually retry the debit
attempt."* This is the one documented configuration where the retry sequencer is legitimately
ours to build. It removes the "isn't this just Smart Retries?" objection at the hook rather
than in Q&A, and it makes Arm B on that rail honestly equal to **zero platform retries plus
Razorpay's lifecycle email/SMS**. No invented "attempt 2/4" counter anywhere.

**CALL 2 — Arm B is rail-dependent and the method mix is pinned before any code exists.**
`config/simulator.yaml` fixes the mix (default: 45% upi_autopay-with-notification, 30% card
subscription, 15% emandate, 10% one-off payment link) and it is committed in Session 0. Arm B
per rail: card subscription = 4 attempts T+0/T+1/T+2/T+3 → `halted`; emandate = holiday-shifted
(T-1, else T-3) and gated on the previous payment's outcome; upi_autopay-with-notification =
zero retries. Lift is reported **per rail and pooled**.

**CALL 3 — Three-valued provenance.** `basis ∈ {REGULATORY, PLATFORM, BUSINESS}`. Rs 15,000 is
PLATFORM (Razorpay's Settings page), not REGULATORY. The 3-contact cap is BUSINESS with a
rationale naming Razorpay's Payment Link reminder cap, not a citation. This is machine-checked.

**CALL 4 — Keep Arm D *and* ISSUER_DOWN.** Do not trade the most vendor-native differentiator
for the most author-generated one. Arm D costs ~1.5h if built in the same session as Arm C.
Its y-axis is **"breaches of my encoded policy rules, by rule"** — a count of my own predicates,
stated as such on the axis and in the VO.

**CALL 5 — Add Arm B′, the volume-matched control.** Razorpay's cadence, spending Arm C's
*realised* per-customer contact budget. This is the only defence against "your lift is just
more messages". 45 minutes once B exists.

**CALL 6 — Escalation is an intrusiveness ladder, not confidence routing.** Ordered
`ChannelSeverity`, a `LADDER_MONOTONE` rule gating rung transitions, VOICE present in the enum
but structurally disabled with a passing negative test.

**CALL 7 — Module 7 (LLM root-cause diagnosis) is a documented stub, permanently.** Its
evaluation is agreement with ground truth the same author wrote, so a high score only proves
the model can invert my own generative process. The AMBIGUOUS bucket routes to `HUMAN_HANDOFF`
and the report prints the rupee value sitting in it. That is a better answer than a model
guessing, and Razorpay's own docs say those reasons carry no diagnostic information.

**CALL 8 — No web app. Rich CLI + live audit pane + one `report.html` build artifact.**
A competitor already ships React Three Fiber; that race is lost and not worth entering.
`report.html` has no server and no state — say exactly that to the panel.

---

## 2. Architecture

### 2.1 Module map

| # | Path | Owns | Session |
|---|---|---|---|
| M1 | `src/core/types.py`, `enums.py` | Frozen dataclasses, closed enums. `Money = NewType('Money', int)` in **paise**, never float. Tz-aware `datetime` only, `Asia/Kolkata`. | 0 |
| M2 | `src/sim/` | The world. Seeded generator; owns **ground truth the agent never sees** (true cause, organic-recovery day, response propensity, literal reply text). Emits real Razorpay webhook envelopes. | 1 |
| M3 | `src/harness/` | The only clock, the only RNG. Day loop `d = 0..H`. Arm registry. Metrics accumulator. | 1 |
| M4 | `src/agent/policy/` | Pure `decide_policy()`. 15 rules, integer severity total order, MODIFY to a fixed point. | 2 |
| M5 | `src/agent/exec/`, `src/audit/` | The **only** actuator. Idempotency, fsync'd append-only JSONL, `project_history` fold, `replay --explain`. | 3 |
| M6 | `src/agent/tier0/` | `(method, error_source, error_step, error_reason)` classifier + bounded proposal generator + ISSUER_DOWN. | 4 |
| M7 | `src/agent/diagnose/` | **STUB.** Protocol + deterministic passthrough + `docs/DECISIONS.md` entry explaining the cut. | — |
| M8A | `src/agent/lang/render.py` | Template grammar, slot filling, compliance validator (I7, I8). | 6 |
| M8B | `src/agent/lang/parse.py` | Hinglish reply → `PromiseToPay`, relative-date resolution. | 7 |
| M9 | `src/llm/` | Anthropic client + **content-addressed response cache**. `RECOVERY_LLM=replay` default. | 0 |
| M10 | `src/eval/` | Paired bootstrap, sign test, per-rail lift, crossover, misspecification sweep, `report.html`. | 1 (skeleton), 8 (full) |
| M11 | `src/ui/` | `rich` renderer, `recovery tail`, `make prove`. | 0 (prove), 3 (tail) |
| M12 | `tests/chaos/` | Duplicate delivery, rotated-secret replay, crash-resume at enumerated indices, torn trailing line. | 3, 8 |

### 2.2 The frozen interface (written Session 0, never changed)

```python
class Decider(Protocol):
    arm: ClassVar[Arm]
    def decide(
        self,
        event:    RevenueAtRiskEvent,   # discriminated union on .surface
        customer: Customer,
        history:  EventHistory,         # a FOLD over the audit log, not a parallel store
        now:      datetime,             # tz-aware Asia/Kolkata, INJECTED
        rng:      random.Random,        # harness-owned, seeded from (run_id, arm, event_id)
    ) -> list[ActionProposal]: ...      # [] means NO_ACTION
```

`decide` is side-effect free. It may not execute, may not write the log, may not read a clock,
may not construct an `ExecutedAction`, and — enforced by an import-linter contract — may not
import anything under `src/sim/`.

```python
def project_history(log: Sequence[AuditRecord], cid: CustomerId, now: datetime) -> EventHistory
```

**There is exactly one source of state and it is `audit.jsonl`.** The policy engine's view of
history and the replay CLI's reconstruction are the same fold, so they cannot drift.

`idempotency_key = sha256(run_id | arm | event_id | action_type | attempt_index)`.
`scheduled_at` is stored as **data on the record**, never in the key — so a legitimate
quiet-hours or NPCI-window reschedule *updates* the record instead of minting a second one.

### 2.3 The five arms

| Arm | Decider | Policy | Purpose |
|---|---|---|---|
| **A** | `[]` always | n/a | organic recovery — the counterfactual |
| **B** | Razorpay native, **per rail** | n/a | the incumbent |
| **B′** | Razorpay cadence, C's realised contact budget | n/a | volume-matched control |
| **C** | Tier-0 → proposal → (language) → gate | **real** | the system |
| **D** | *identical to C* | `NullPolicy` (always ALLOW) | the price of the gate |

Arm D is where the invariant predicates stop asserting and start **counting**. The same code
that turns CI red is the measurement instrument.

### 2.4 Data flow

```
  seed ─▶ ┌────────────────────────────────────────────────────────────────┐
          │ M2 SIMULATOR   src/sim/                                        │
          │ ground truth the agent never sees: true cause · organic day ·  │
          │ reply text · P(pay | action, reason, days)                     │
          │ emits real payment.failed / subscription.* / payment.downtime.*│
          │ envelopes, error_* FLATTENED, amounts in paise                 │
          └──────────────────────┬─────────────────────────────────────────┘
  ═══════ F I R E W A L L ═══════╪══════════════════════════════════════════
  tests/arch/test_i9_sim_firewall.py  (import-linter, 0 edges, N modules)
                                 ▼
  ┌───────────────────────────────────────────────────────────────────────┐
  │ M3 HARNESS — sole owner of clock and RNG · day loop · 30 seeds        │
  │              arms A B B′ C D · metrics accumulator                    │
  └──┬────────────────────────────────────────────────┬───────────────────┘
     │ decide(event, customer, history, now, rng)     │ Port: sms/wa/debit/link
     ▼                                                │
  ┌────────────────────────────────────────────┐      │
  │ ARM C DECIDER            src/agent/         │      │
  │  M6 Tier-0  4-tuple key                    │      │
  │    ├─ ISSUER_DOWN → suppress, don't consume│      │
  │    └─ AMBIGUOUS (doc-defined) → M7 STUB    │      │
  │       → HUMAN_HANDOFF (rupees reported)    │      │
  │  M8B reply → PromiseToPay → PROMISE_ACTIVE │      │
  │  M8A slots → template grammar → body       │      │
  └────────────────────┬───────────────────────┘      │
                       │ list[ActionProposal]         │
                       ▼                              │
  ┌────────────────────────────────────────────┐      │
  │ M4 POLICY ENGINE   pure · 15+2 rules       │      │
  │ basis · citation · clause · effective_date │      │
  │ binds · severity (tested total order)      │      │
  │ ALLOW / MODIFY(full replacement) / DENY    │      │
  │ MODIFY re-run to fixed point, cap 2        │      │
  └────────────────────┬───────────────────────┘      │
                       │ PolicyVerdict                │
            DENY ──────┴────── ALLOW / MODIFY         │
              │                    │                  │
        (refusal logged)  ┌────────▼─────────┐        │
                          │ M5 EXECUTOR      │────────┘
                          │ THE ONLY ACTUATOR│
                          │ idem · fsync/rec │
                          └────────┬─────────┘
                                   ▼
  ┌───────────────────────────────────────────────────────────────────────┐
  │  audit.jsonl  ──── THE ONLY STATE ────                                │
  │  project_history(log, cid, now) → EventHistory                        │
  │  recovery replay <id> --explain   │   recovery tail                   │
  └────────────────────┬──────────────────────────────────────────────────┘
                       ▼
  ┌───────────────────────────────────────────────────────────────────────┐
  │ M10 EVAL  paired bootstrap · sign test · per-rail lift · crossover ·  │
  │           Arm D breach counts · misspecification sweep · report.html  │
  │ M11 SURFACE  rich · recovery tail · make prove                        │
  └───────────────────────────────────────────────────────────────────────┘
```

### 2.5 Boundaries the linter enforces

1. `src/agent/**` may not import `src/sim/**` (import-linter contract).
2. `ExecutedAction` is structurally unconstructible outside `src.agent.exec.executor`
   (AST + import-graph test, not a grep — a grep is not a proof and a panel knows it).
3. Nothing outside `src/harness/` calls `datetime.now()` or the global `random` module
   (AST test over the whole tree).
4. Every rule in `config/policy.yaml` satisfies the provenance schema (§4).

---

## 3. The invariants

Nine. I1–I8 are safety/behavioural properties about customers and money. I9 is **epistemic** —
it protects the measurement, not a customer — and is listed with the others and labelled as
such, because it is the single claim that converts "your metrics are circular" into "the agent
acts under uncertainty about a world it cannot read".

| ID | Statement (machine-checkable) | Test that proves it |
|---|---|---|
| **I1 AUTHORITY** | For every `ExecutedAction` in the log there is an immediately preceding `Verdict` with decision ∈ {ALLOW, MODIFY} whose **effective** proposal hash equals the executed action's proposal hash; and no module outside `src.agent.exec` can construct an `ExecutedAction`. | `tests/invariants/test_i1_authority.py::test_no_execution_without_matching_allow` (linear scan, all arms × seeds) + `tests/arch/test_i1_executor_is_sole_actuator.py::test_constructor_guard_and_import_graph`. The hash equality is what catches the MODIFY bug where the executor sends the original instead of the replacement. |
| **I2 CONSENT_IS_ABSORBING** | Once OPT_OUT is observed at T, zero outbound contacts execute for that customer at any time > T, on any channel, for any event type, for the rest of the run — no expiry, no cooling-off; and no consent-re-solicitation executes within 90 days of T. | `test_i2_consent_absorbing.py::test_optout_is_absorbing` (hypothesis inserts an opt-out at a random index of a random-length stream; the shrinker hunts the boundary off-by-one) + `::test_reconsent_denied_day_89_permitted_day_91`. Grounding: TCCCPR (2nd Amdt) 2025, Schedule entry (g); DPDP 2023 s.6(4)/s.7(a). |
| **I3 TIME_WINDOW** | Every executed contact is inside the window permitted for its `(MessageCategory, ConsentBasis, Channel)` triple, and every executed debit inside the window permitted for its rail, in Asia/Kolkata. Contact default 10:00–21:00. UPI AutoPay execution only before 10:00, 13:00–17:00, after 21:30. Lender 08:00–19:00 **only** when `merchant_is_regulated_lender` is true, which is false by default. | `test_i3_time_window.py::test_contact_inside_permitted_window`, `::test_debit_inside_rail_window`, and **`::test_lender_rule_does_not_fire_for_a_payment_aggregator`** — the negative test is the point. Plus `tests/chaos/test_clock_boundary.py` running the identical batch at 09:59 and 10:01 IST. |
| **I4 DEBIT_ELIGIBILITY** | No `RETRY_DEBIT` executes when any of: the reason is terminal (`mandate_expired`, `mandate_cancelled`, `mandate_not_active`, `invalid_token`, `card_expired`, `debit_instrument_blocked`); `subscription.auth_attempts` read off the entity is already 4; no `SEND_PRE_DEBIT_NOTICE` for the same mandate executed ≥24h earlier; `amount_paise > 1_500_000` on a Razorpay Cards/UPI recurring rail; or the rail is a **domestic card post-exhaustion**, where manual charging is not supported at all. | `test_i4_debit_eligibility.py::test_no_ineligible_debit` (hypothesis over generated mandate lifecycles) + five targeted unit tests, one per clause, each firing and not firing one unit either side of the boundary — including `::test_rs_50000_insurance_mandate_is_denied_on_razorpay_rail`. |
| **I5 BOUNDED_ESCALATION** | Per (customer, event): executed contacts ≤ cap; consecutive contacts ≥ cooldown apart; rolling-30-day channel spend ≤ budget in paise (LLM tokens tracked separately so the compliance cap is not entangled with model pricing); the ladder `SILENT_RETRY < SMS < WHATSAPP < VOICE < HUMAN_HANDOFF < WRITE_OFF` is monotone non-decreasing and never skips a rung; **no VOICE action ever executes** (channel disabled); every workflow reaches a terminal state within the horizon. | `test_i5_bounded_escalation.py::test_frequency_cost_and_ladder_bounds` (hypothesis: duplicate events, same-day storms, cross-event-type storms) + `::test_voice_is_never_executed`. Rolling window, never calendar — a calendar reset creates the month-boundary burst the rule exists to prevent. |
| **I6 EXACTLY_ONCE** | For any permutation, duplication, truncation or crash-and-resume of the stream, the **canonical projection** — `sorted(idempotency_keys)` + per-customer contact counts + recovered paise — is identical to the duplicate-free uninterrupted run. Never byte-equality of the log (a resumed log legitimately contains a crash marker); `wall_ts` is excluded from every hash. | `test_i6_exactly_once.py::test_exactly_once_under_permutation_and_duplication` (hypothesis) + `::test_crash_resume_matches_uninterrupted_run` parametrised over an **enumerated** list of step indices, never a random kill point + `::test_torn_trailing_line_resume` (truncate to a byte offset inside the final record). Includes the specific regression: reschedule across a window boundary via MODIFY, assert exactly one execution. |
| **I7 GROUNDED_LANGUAGE** | Every rendered body contains no numeral (ASCII **and** Devanagari ०–९), currency amount, date, percentage or commitment token absent from the validated slot values; and no token from the forbidden-commitment lexicon (waiver, settlement, guarantee, legal action, …). | `test_i7_grounded_language.py::test_no_ungrounded_values_in_message` — hypothesis fuzzes slots with adversarial amounts, Devanagari digits and lakh/comma formatting, and replays adversarial model outputs from the committed cache. Without the Devanagari case the regex passes vacuously on exactly the input class that matters for a Hinglish product. |
| **I8 CONTENT_CLASS_INTEGRITY** | No message executes whose computed content class exceeds the consent basis available. If the body contains a promotional token, the message reclassifies Service → Promotional (TCCCPR cl.(au) second proviso), which needs explicit consent plus an in-message opt-out, so a fully-blocked recipient on inferred consent yields DENY. Any message > 30 min after the triggering transaction is not Transactional (cl.(bt)). | `test_i8_content_class.py::test_promo_contamination_downgrades_consent_and_denies` + `::test_transactional_window_expires_at_30_minutes`. This is the only invariant where an LLM's word choice flips a compliance verdict. |
| **I9 SIM_FIREWALL** *(epistemic, not safety — argued for separately)* | No module under `src.agent.*` may transitively import `src.sim.*`, and no ground-truth field appears in any event schema the agent receives. | `tests/arch/test_i9_sim_firewall.py::test_agent_never_imports_sim` (import-linter contract, transitive, prints edge count and modules scanned) + `::test_ground_truth_fields_absent_from_event_schema`. |

### Rejected candidates, and why (say this out loud in the panel)

- **AUDIT_COMPLETENESS** — "every transition is reconstructible from the log alone". Rejected:
  all nine invariants are checked by *folding the log*, so this is their precondition.
  Promoting it makes the set circular — you'd use the log to prove the log. Kept as a named
  architectural property with `test_replay_reconstructs_canonical_state_from_log_alone`.
- **MONOTONIC_LEDGER** — "no action increases what the customer owes". Rejected: reduces to a
  type constraint. Enforced by a validator asserting `proposal.amount_paise <= event.amount_paise`.
- **"Tier-0 coverage ≥ 70%"** — Rejected: a quality metric that legitimately moves when
  `config/simulator.yaml` changes, so a config edit would turn CI red and teach you nothing.

---

## 4. Policy rules and provenance

`config/policy.yaml`. Every rule carries `basis`, `severity` (integer, tested total order), and:

- `basis: REGULATORY` → **must** have `citation` (document number + clause), `effective_date`,
  `binds` ∈ {issuer, acquirer, merchant, sender, lender}, and the citation must resolve to a
  row in `docs/REGULATIONS.md`.
- `basis: PLATFORM` → **must** have `citation` that is a `razorpay.com/docs` or NPCI URL, and
  a `confidence` ∈ {PRIMARY, REPORTED}.
- `basis: BUSINESS` → **must not** have a citation; **must** have a free-text `rationale`.

A schema test enforces all three, and a diff test asserts `policy.yaml` and `REGULATIONS.md` agree.

| Rule | basis | severity | citation / rationale | binds |
|---|---|---|---|---|
| `CONSENT_REVOKED_90D` | REGULATORY | 100 | TCCCPR (2nd Amdt) 2025, Schedule entry (g); DPDP 2023 s.6(4)/7(a) | sender |
| `PREDEBIT_NOTICE_NOT_MATURE` | REGULATORY | 88 | RBI/DPSS/2026-27/396 cl.6(a), 21 Apr 2026 | **issuer** (reaches us via cl.10(c)) |
| `TCCCPR_BLOCKED_PREFERENCE` | REGULATORY | 86 | TCCCPR 2018 cl.(z) as substituted 2025 + Sch-II Note-3; EM para 39 | sender |
| `TCCCPR_PROMO_CONTAMINATION` | REGULATORY | 84 | TCCCPR cl.(au), second proviso | sender |
| `MANDATE_INELIGIBLE` | PLATFORM | 82 | Razorpay UPI subsequent-payments reason→remedy table | merchant |
| `CARD_RETRY_UNAVAILABLE` | PLATFORM | 80 | *"Manual charging of a domestic card is not supported."* (twice, verbatim) | merchant |
| `RAZORPAY_RECURRING_LIMIT_15K` | PLATFORM | 78 | *"Cards and UPI currently support recurring payments up to ₹15,000."* | merchant |
| `DISPUTE_HOLD` | BUSINESS | 76 | rationale: triggered by `payment.dispute.created/.under_review/.action_required`; released on `.won/.lost/.closed` | — |
| `TCCCPR_TRANSACTIONAL_WINDOW` | REGULATORY | 60 | TCCCPR cl.(bt) — 30 minutes | sender |
| `LADDER_MONOTONE` | BUSINESS | 55 | rationale: intrusiveness must not skip a rung; VOICE disabled by config | — |
| `OUTREACH_BUDGET` | BUSINESS | 50 | rationale: ≤3 contacts per rolling 30d, calibrated to Razorpay's own Payment Link reminder cap of 3 | — |
| `COOLDOWN_ACTIVE` | BUSINESS | 45 | rationale: min days between consecutive contacts | — |
| `TCCCPR_TIME_BAND` | REGULATORY | 30 | TCCCPR 2018, **Schedule-II, item 3, Note-1** — bands (i),(ii),(iii),(ix) default OFF → 10:00–21:00 | sender |
| `UPI_AUTOPAY_EXECUTION_WINDOW` | PLATFORM (`confidence: REPORTED`) | 25 | NPCI UPI OC-215, 21 May 2025, *as reported* — permitted before 10:00, 13:00–17:00, after 21:30 | merchant |
| `RECOVERY_AGENT_HOURS` | REGULATORY | 20, **default OFF** | RBI Responsible Business Conduct Directions, 2025 (28 Nov 2025; prior instructions repealed via DOR.RRC.REC.302/33-01-010/2025-26), as amended by circulars notified 6 Aug 2026, in force 1 Jan 2027 — 08:00–19:00 | **lender** |

Added later: `ISSUER_DOWN` (PLATFORM, sev 70, Session 4 — needs the downtime stream) and
`PROMISE_ACTIVE` (BUSINESS, sev 65, Session 7). **17 rules in the finished system.**

### Regulatory claims register — everything below is on the fact-checker's safe list

Nothing else goes on camera, in the README, or in a citation string.

- RBI/DPSS/2026-27/396, *Digital Payments – E-mandate Framework, 2026*, 21 Apr 2026, effective
  immediately; **clause 11 repeals all eight prior e-mandate circulars** (2019–2024). Applies to
  cards / PPI / UPI — **not** NACH/eNACH.
- cl.6(a) verbatim: *"An issuer shall send a pre-transaction notification to the customer, at
  least 24 hours prior to the actual charge / debit."* Five mandatory contents in 6(b); customer
  channel choice in 4(d); FASTag/NCMC the only exemptions in 6(d); cl.7 post-transaction
  notification now must carry grievance-redressal details.
- cl.10(c) verbatim: *"An acquirer shall ensure compliance with these directions by merchants
  on-boarded by them."* **This is the only hook that reaches a merchant-side tool. Say it exactly
  this way. Never say the framework "binds merchants".**
- cl.8 AFA: ₹15,000 general, ₹1,00,000 for insurance / MF / credit-card bills. History
  ₹2,000 (Aug 2019) → ₹5,000 (Dec 2020) → ₹15,000 (Jun 2022) → ₹1,00,000 (Dec 2023).
- TCCCPR 2018 **Schedule-II, item 3, Note-1**: bands (i) 00:00–06:00, (ii) 06:00–08:00,
  (iii) 08:00–10:00, (ix) 21:00–24:00 are default OFF for all customers → **10:00–21:00 IST**.
- TCCCPR cl.(au) second proviso verbatim: *"if promotional content is mixed with any type of
  Transactional or Service Message, such Message shall be treated as a Promotional Message."*
- TCCCPR cl.(bt): Transactional = *"in response to Customer initiated transaction within thirty
  minutes of the transaction"*. A day-3 dunning message is categorically not transactional.
- 90-day re-consent bar, verbatim from the 2025 Schedule amendment entry (g).
- DND is not an automatic DENY — FULLY BLOCK blocks only service messages *requiring explicit
  consent* plus promotional; EM para 39 names *"EMI reminders, periodic balance alerts"* as
  inferred-consent service messages valid *"for the duration/ discharge of the contract"*.
- DLT content-template constraints: max three variables absent recorded justification, each
  variable pre-tagged, minimum 30% fixed content, one template ↔ one header.
- The 08:00–19:00 recovery window binds **RBI-regulated lenders only** — the circular never
  mentions payment aggregators or merchants. Cite the RBC Directions, 2025 as live; the
  12 Aug 2022 circular as ancestor.
- **No NPCI cap exists on re-presenting a failed NACH debit.** NPCI/2023-24/NACH/001 caps
  *mandate registration* resubmission only. Say `MAX_RETRIES` for NACH is a business default.
- DPDP s.7 is a closed list of nine legitimate uses; s.7(a) is the lawful basis for dunning and
  self-terminates on objection. Rules 2025 notified 13 Nov 2025; Consent Manager 13 Nov 2026;
  full compliance 13 May 2027.
- CoFT RBI/2021-22/96: *"no entity in the card transaction / payment chain, other than the card
  issuers and / or card networks, shall store the actual card data"*; tokens unique per
  (card, token requestor, merchant). Still live — not repealed by the PA Directions 2025.
- Razorpay: T+0/T+1/T+2/T+3 card subscription ladder → `halted`; emandate holiday-shifted and
  gated on the previous outcome; **ten** lifecycle notification stages; retry cadence **not**
  merchant-configurable; *"Manual charging of a domestic card is not supported."*;
  *"Optimizer rules apply only for the first-time registration payment… Optimizer Rules will not
  be applicable for subsequent payments."*; *"We will not attempt any retry if the debit fails
  for tokens with the notification object in the created order."*; `auth_attempts` 1→4 read off
  the subscription entity; Payment Link reminders max 3, sent only 11AM–12PM and 3PM–5PM;
  `payment.failed` flattens `error_*` onto the payment entity, amounts in **paise**;
  `X-Razorpay-Signature` is HMAC-SHA256 over the **raw** body, 2XX within 5 seconds or retry
  with exponential backoff for 24h then the webhook is **disabled**; *"Cards and UPI currently
  support recurring payments up to ₹15,000."*; UPI Collect deprecated 28 Feb 2026 with mandate
  execute/modify/revoke exempt.

### Forbidden — never say these

- "Schedule I" for the time bands or the content categories. It is **Schedule-II**.
- `server_error` in the AMBIGUOUS bucket. It is documented as *"Technical error at Razorpay's
  server"* — diagnostic. Bucket = `payment_failed`, `card_declined`, `payment_declined`,
  `payment_cancelled`. Four, not five.
- RBI/2022-23/108 as the **live** recovery-agent instrument.
- The 2026 RBC amendments as "drafts expected 1 July 2026". Notified 6 Aug 2026, in force
  1 Jan 2027, per-class amendment numbers differ.
- ₹1,00,000 recurring for insurance/MF/credit-card bills **on a Razorpay rail**. Razorpay's
  limit is a flat ₹15,000 with no category exception.
- "Razorpay initiates pre-debit notifications ~36 hours ahead." `payment_after` defaults to
  **25 hours**; Razorpay *recommends* **48**; the 24–36h figure is settlement visibility.
- "8 subscription lifecycle stages". Ten.
- "~95 reason values". 123 rows (70 Bad Request, 53 Gateway) — or don't cite a number.
- A documented three-value `code` enum. Only BAD_REQUEST_ERROR and GATEWAY_ERROR appear.
- "`charge_at` advances exactly one day per failure" as documented. It is an inference.
- Arm D "breaks the law N times". It **breaches my encoded policy rules** N times.
- "Doing it would have been illegal" about a merchant executing a debit under cl.6(a).
  Say: *"that's an issuer obligation, and our acquirer is required under cl.10(c) to make us
  comply."*
- ₹50,000 UPI Autopay merchant-debit cap; auto-revocation of a mandate on first failure;
  the full NACH return/reject table as primary-sourced NPCI ground truth.

Also: the Tier-0 classifier **tolerates out-of-enum `error_source` values** rather than
asserting on them, because Razorpay's own `payment.failed` netbanking sample carries
`error_source: "bank"`, which is not in the documented netbanking source list.

---

## 5. Session plan

Ten sessions. **60 hours honest.** The never-cut spine is sessions 0–5 at **37 hours**, and it
is a complete submission satisfying all four clauses of the bar with one LLM component.

| # | Title | h | Ends with (demoable) |
|---|---|---|---|
| 0 | Foundation and Frame | 6 | `make prove` prints the 9-row guarantee table, all RED, every test path named; `make demo-frame` renders the cold-open frame from a fixture in 80×30 with ₹ and Devanagari |
| 1 | The World and the Scoreboard | 8 | `make eval ARMS=A,B SEEDS=30` prints recovered ₹ per arm **per rail**, from a real run, under 90s |
| 2 | The Gate | 7 | `recovery explain --proposal <f>` prints the rule ladder with citations; the cold-open DENY frame renders for real; 4 `prove` rows green |
| 3 | The Actuator and the Receipt | 6 | `recovery replay evt_… --explain` in one pane, `recovery tail` streaming in the other; `make chaos-duplicate` prints `NO_OP … charges=1 audit_records=4` |
| 4 | Tier 0, Arm C, Arm D | 5 | `make eval ARMS=A,B,C,D` — money **and** breach columns; the whole thesis on screen; **the bar is now met with zero LLM calls** |
| **5** | **FREEZE — record submission v1** | **5** | A complete submission in a private link: public repo, 5-min video, README, ARCHITECTURE.md, REGULATIONS.md, POSTMORTEM.md |
| 6 | Outreach and the Contamination Beat | 5 | `make outreach --adversarial` — model slots "10% off", I8 flips ALLOW→DENY, model regenerates clean and it sends |
| 7 | Replies, Promises, and the Ladder | 7 | `recovery parse --eval` prints the confusion matrix with Wilson intervals and 3 failure rows; `recovery demo-ladder` shows a customer climbing and being blocked at a rung |
| 8 | The Measurement | 6 | `make report` → report.html: per-rail lift, paired bootstrap + sign test, Arm B′, Arm D breach chart, crossover, misspecification sweep |
| 9 | Re-record, Defend, Submit | 5 | Submission v2 + a 45-minute defence drill |

**Hour-32 gate.** If Session 4 is not green by hour 32, cuts 1–3 fire immediately, without
renegotiation, and Session 5 starts.

### If you only have 30 hours

Run sessions 0–4 with cuts 1, 2 and 3 pre-applied (9 rules not 15; no Arm B′; no `recovery
tail`; 10 seeds not 30) — about **24 hours** — then Session 5's freeze at **5 hours**. Total 29.
You ship: simulator, harness, five arms, a policy gate with citations, an executor with a
replay CLI, Tier 0, per-rail lift with a paired CI, nine invariants proved, a recorded video and
a README. **That satisfies all four clauses of the bar and contains zero LLM calls.** The
README then says, as a deliberate scope decision, that the language layer ships as a specified
interface and a stub. That is a stronger submission than a half-finished LLM layer.

---

## 6. Ready-to-paste session prompts

Paste one per session, in order.

---

### SESSION 0 — Foundation and Frame

```
This session CREATES CLAUDE.md. There is no CLAUDE.md to read yet — you are writing it.
Before writing any code: state your approach, list the files you will create, name the two
decisions in this session that would be most expensive to change later, then stop and wait
for go-ahead.

BLOCKING, FIRST 20 MINUTES, BEFORE ANY CODE. I will do this, not you, but do not proceed
until I confirm: page through https://forms.gle/d9r2gvxp8cmoZhon9 and confirm (a) the actual
deadline — 5 September comes from a tweet and is NOT on the official page, (b) the graduation
year and in-person-Bangalore-from-September gates, (c) whether the "what broke and how you got
out" field exists and how it is worded. Also run `ant auth status`. If eligibility fails,
nothing below matters.

Then, in this order:

1. Environment. git init. Python 3.14.6 here is EXTERNALLY-MANAGED so bare pip refuses:
   python3 -m venv .venv, then a PINNED requirements.txt with pytest, hypothesis, pydantic,
   matplotlib, rich, import-linter, anthropic, pyyaml. Commit the lockfile. .gitignore must
   include .venv, __pycache__, .hypothesis, .cache. Makefile with: test, prove, eval, demo,
   demo-frame, demo-live, report, chaos, check-glyphs, refresh-cache. Install noto-fonts-extra
   and ttf-indic-otf and set the terminal to Adwaita Mono or Maple Mono — I have verified on
   this machine that JetBrainsMono, DejaVu Sans Mono, CaskaydiaCove and Liberation Mono ALL
   fall back to proportional FreeSans for U+0915, and that ₹ (U+20B9) falls out of
   JetBrainsMono. Write `make check-glyphs` as a smoke test that fails if either glyph does
   not render in a monospace cell, and wire it into `make demo`.

2. CLAUDE.md. Write it in full. It must contain, verbatim and enumerated: the nine invariants
   I1..I9 with their exact test file paths; the determinism rules (no datetime.now() outside
   src/harness, no global random outside src/harness, Money is int paise never float, all
   datetimes tz-aware Asia/Kolkata, all I/O behind ports); the layering rule (src/agent may
   not import src/sim); the executor rule (only src.agent.exec.executor may construct an
   ExecutedAction); and the config rule (every threshold lives in config/, never in code).
   Include, verbatim, this line from my original plan: "the policy must not depend on the
   world being merciful."

3. Module 1: src/core/types.py and enums.py. Frozen dataclasses, closed enums, zero internal
   dependencies. Money = NewType("Money", int) in paise. Types: Customer, RevenueAtRiskEvent
   (discriminated union on .surface), FailureEvent (mirrors the REAL payment.failed envelope
   with error_code / error_description / error_source / error_step / error_reason FLATTENED
   onto the payment entity, amounts in paise, plus subscription_id, auth_attempts, charge_at,
   mandate_state, notification_object_present: bool), ActionProposal (with scheduled_at:
   datetime NOT date, purpose: MessageCategory, channel: Channel, severity_rung:
   ChannelSeverity, attempt_index: int, slots: Mapping[str,str]), PolicyVerdict (with
   rules_evaluated and rules_fired as PLURAL tuples, strictest: RuleName, severity: int,
   citation: str, basis: RuleBasis, binds: str, modified_proposal: ActionProposal|None),
   ExecutedAction, PromiseToPay, AuditRecord, EventHistory.
   Enums, closed: Arm{A,B,B_PRIME,C,D}; Surface{PAYMENT_FAILURE, MANDATE_DEBIT_FAILURE,
   SUBSCRIPTION_RENEWAL_FAILURE, INVOICE_OVERDUE, CHECKOUT_ABANDONMENT}; PaymentMethod;
   Decision{ALLOW,MODIFY,DENY}; RuleBasis{REGULATORY,PLATFORM,BUSINESS}; MessageCategory
   {TRANSACTIONAL, SERVICE_INFERRED, SERVICE_EXPLICIT, PROMOTIONAL}; ConsentBasis;
   ChannelSeverity as an ORDERED enum SILENT_RETRY < SMS < WHATSAPP < VOICE <
   HUMAN_HANDOFF < WRITE_OFF; RuleName; ReasonCode; Intent; Outcome.

4. src/harness/protocol.py: the frozen Decider protocol exactly as written in the plan, and
   the signature of project_history(log, customer_id, now) -> EventHistory. Do not implement
   either yet. This file is never changed after today.

5. Six config files, all committed: policy.yaml (all 15 rules with basis/severity and, per
   basis, citation+effective_date+binds OR citation+confidence OR rationale — the provenance
   schema is in section 4 of my plan and you must follow it exactly); simulator.yaml
   (population 400, horizon 45 days, and the PINNED payment-method mix: 45% upi_autopay with
   notification object, 30% card subscription, 15% emandate, 10% payment_link — plus the
   PRE-REGISTERED ambiguous-reason share); calibration.yaml (every generator parameter carries
   a mandatory source: URL); chaos.yaml; pricing.yaml (model id, $/MTok, PINNED USD-INR rate);
   run.yaml (30 seeds, arms).

6. src/llm/: the Anthropic client and a CONTENT-ADDRESSED response cache keyed on
   sha256(model_id, prompt_version, rendered_prompt, tool_schema), stored under
   fixtures/llm_cache/ and committed. RECOVERY_LLM=replay is the DEFAULT and hard-fails on a
   cache miss; record and live are the other modes. Handle stop_reason == "refusal" (HTTP 200,
   empty content) BEFORE touching response.content, and 429/timeout with backoff. Use
   output_config format or strict:true tools; do NOT use assistant prefill, it returns 400.
   Record model_name, prompt_version and response.usage on every call. Build this NOW, not
   later: sampling params are removed and return 400 on every current Claude model and there
   is no seed, so a recorded cache is the only route to the determinism sessions 8 and 9
   assert, and retrofitting it after two LLM modules exist means re-plumbing every call site.

7. docs/DEMO.md: the full 5-minute script with timecodes AND the literal 80-col x 30-row
   terminal frames every CLI must later print, including the cold open exactly as specified in
   my plan. From this session on, "the CLI prints the frame DEMO.md specifies" is a
   done-condition on every session. Also docs/REGULATIONS.md skeleton (rule_id, document,
   clause, effective_date, binds, basis, confidence) and an UNVERIFIED section; docs/DECISIONS.md
   recording the Module 7 cut and the Arm definitions; BREAKAGE.md with one worked example
   defining its format.

8. tests/conftest.py: a hypothesis profile named "ci" with derandomize=True, max_examples=500,
   deadline=None, and a separate randomized "dev" profile. A repo whose headline claim is
   determinism cannot have a nondeterministic test suite.

9. src/ui/prove.py and `make prove`: print a 9-row table — invariant id, statement in eight
   words, test path, generated-case count, PASS/FAIL — plus four footer rows: firewall edge
   count and modules scanned; calibration params carrying a source URL; policy rules carrying
   valid provenance; and the lender negative test. Every row is RED today because no test
   exists. That is the point: it is a scoreboard of claims not yet met.

Done when: `make prove` prints the 9-row table with every row RED and every named test path
correct; `make check-glyphs` is green; `make demo-frame` renders the cold-open frame from a
hand-written fixture through the real rich renderer, fits 80x30, and shows ₹ and one Devanagari
string without tofu; and `pip install -r requirements.txt` works from a fresh clone.
```

---

### SESSION 1 — The World and the Scoreboard

```
Read CLAUDE.md first and follow it. Before writing code: state your approach, list the tests
you will write, name what in CLAUDE.md this session could violate, then stop and wait for
go-ahead.

Build the measuring instrument FIRST, because measurement is this project's entire thesis and
the instrument therefore deserves the most debugging time, not the least.

Module 2, src/sim/. A seeded, pure, day-by-day generator of a synthetic merchant book. It owns
GROUND TRUTH THE AGENT NEVER SEES: the true failure cause, whether and on which day the
customer recovers organically, response propensity, the literal Hinglish reply text, and
P(pay | action, reason, days_since). It emits byte-shaped REAL Razorpay envelopes — payment.failed
with error_code/error_description/error_source/error_step/error_reason FLATTENED onto the payment
entity, amounts in paise, plus subscription.pending / .halted / .charged, invoice.expired,
payment_link.paid, and a payment.downtime.started/.updated/.resolved side-channel carrying
method, severity, and instrument (bank / issuer / network / psp incl. bhim / vpa_handle /
card_type / flow). auth_attempts increments 1 to 4 on the card-subscription rail and is read
off the entity, never counted privately. Every generator parameter comes from
config/calibration.yaml and every one carries a source: URL — write a test asserting that.
The payment-method mix is whatever simulator.yaml says; do not hardcode it.

Module 3, src/harness/. Sole owner of the clock (a logical day loop 0..H, tz-aware
Asia/Kolkata) and the only RNG (seeded from run_id, arm, event_id). Implements the frozen
Decider protocol from Session 0. Runs every arm through an IDENTICAL code path. Accumulates
metrics including token usage, so that "cost per recovered rupee" is answerable on day one
rather than discovered at hour 45 to be unrepresentable.

Arm A: returns [] always. Organic recovery. The counterfactual.

Arm B: Razorpay's DOCUMENTED native behaviour, and it is RAIL-DEPENDENT. This is the most
important definition in the project and it costs zero build time because the harness does not
exist yet.
  - card subscription: 4 attempts at T+0/T+1/T+2/T+3, subscription moves to pending between
    attempts, then halted; templated English email AND SMS at Charge Failed and Halted with an
    Update Card link.
  - emandate: holiday-shifted (charge T-1 if T is a holiday, T-3 if both T and T-1 are), and
    the next retry only fires once the previous payment's outcome is known.
  - upi_autopay WITH the notification object on the order: ZERO platform retries. Razorpay's
    docs say verbatim "We will not attempt any retry if the debit fails for tokens with the
    notification object in the created order." Only the lifecycle notifications fire.
  - payment_link: reminders capped at 3, sent only 11AM-12PM and 3PM-5PM.
Label the arm on every chart axis as "Razorpay default" with the per-rail behaviour named.

Module 10 skeleton, src/eval/: a metrics accumulator and a rich-rendered scoreboard CLI. The
table must print, PER ARM and PER RAIL: events, recovered count, recovered ₹, contacts per
recovery, and a policy-breach column (zero for now).

Also this session: tests/arch/test_i9_sim_firewall.py — an import-linter contract asserting
src.agent may not transitively import src.sim, printing edge count and modules scanned, plus a
test that no ground-truth field name appears in any event schema the agent receives. It is
about twenty lines and it is the highest value-per-minute item in the whole build: it converts
"you wrote the world and the answer key" into "the agent acts under uncertainty about a world
it cannot read."

Tests: the calibration source-URL test; the firewall test; a determinism test asserting two
runs at the same seed produce identical canonical projections; a schema-conformance test
asserting the simulator's payment.failed output validates against the documented envelope
shape; a test that the method mix in a run matches simulator.yaml within tolerance.

Done when: `make eval ARMS=A,B SEEDS=30` completes in under 90 seconds and prints a real
rupee table per arm per rail; three rows of `make prove` are green (I9 plus the two footer
rows for firewall and calibration).
```

---

### SESSION 2 — The Gate

```
Read CLAUDE.md first and follow it. Before writing code: state your approach, list the tests
you will write, name what in CLAUDE.md this session could violate, then stop and wait for
go-ahead.

Module 4, src/agent/policy/. A pure function: given an ActionProposal, the EventHistory, the
Customer, and now: datetime (tz-aware Asia/Kolkata — NOT a date; quiet hours are a question
about a time of day and a date cannot answer it), return a PolicyVerdict of ALLOW / MODIFY /
DENY carrying rules_evaluated and rules_fired as PLURAL tuples, the strictest rule, its
severity, its citation and its binds. No I/O, no LLM, no randomness, no clock read.

Fifteen rules, each a separate individually testable predicate returning a verdict or None,
exactly as tabulated in section 4 of my plan, with these non-negotiable details:

  - TCCCPR_TIME_BAND is 10:00-21:00 IST and the citation string is "TCCCPR 2018, Schedule-II,
    item 3, Note-1". It is NOT Schedule I. Bands (i),(ii),(iii),(ix) are default OFF for all
    customers irrespective of registration status; that is why the boundary is 10:00 and not
    the folk 09:00, and I must be able to say that from memory.
  - TCCCPR_BLOCKED_PREFERENCE is NOT a blanket DND deny. It is a function of
    (message_category, consent_basis, contract_status): deny promotional to a fully-blocked
    number; ALLOW service-under-inferred-consent while the contract subsists; deny once the
    contract is discharged. A blanket deny is factually wrong post-February-2025 and would
    silently destroy Arm C's recovery numbers while looking like a bug.
  - PREDEBIT_NOTICE_NOT_MATURE cites RBI/DPSS/2026-27/396 cl.6(a) and its binds field is
    "issuer". Print, on screen, that it reaches us via cl.10(c): "An acquirer shall ensure
    compliance with these directions by merchants on-boarded by them." Never describe a
    merchant debit as "illegal" under 6(a).
  - RAZORPAY_RECURRING_LIMIT_15K is basis PLATFORM, a flat ₹15,000 for Cards and UPI recurring
    with NO category exception, cited to Razorpay's Subscriptions Settings page. Write a test
    asserting a ₹50,000 insurance mandate is DENIED on this rail. RBI's ₹1,00,000 category
    ceiling goes in REGULATIONS.md as context only, explicitly marked as not available here.
  - RECOVERY_AGENT_HOURS is lender-only, default OFF, cited to the RBI Responsible Business
    Conduct Directions, 2025 (28 Nov 2025; prior instructions repealed via
    DOR.RRC.REC.302/33-01-010/2025-26), as amended by the circulars notified 6 August 2026 and
    in force 1 January 2027. Do NOT cite RBI/2022-23/108 as live. Write a NEGATIVE test,
    test_lender_rule_does_not_fire_for_a_payment_aggregator, asserting it does not fire in the
    default merchant configuration. Implementing a rule behind a default-false flag and
    asserting it does NOT fire is a rarer and more convincing artifact than implementing it.
  - UPI_AUTOPAY_EXECUTION_WINDOW permits before 10:00, 13:00-17:00, and after 21:30, and
    BLOCKS 10:00-13:00 and 17:00-21:30. Verify your arithmetic against those windows on every
    boundary test; a MODIFY that fires on a time that is actually permitted is worse than no
    rule at all. basis PLATFORM, confidence REPORTED, cited as "NPCI UPI OC-215, 21 May 2025,
    as reported" — npci.org.in returns 403 to automated fetch and I have not read the PDF.
  - LADDER_MONOTONE gates transitions on the ordered ChannelSeverity enum: the rung may not
    decrease and may not skip. VOICE is present in the enum and disabled in config, with a
    test asserting no VOICE action is ever executed. This is what makes "compliant escalation"
    mean intrusiveness escalation, which is what a payments company means by it, rather than
    confidence routing, which is not a compliance concept.

Precedence: DENY beats MODIFY beats ALLOW; the reason code names the STRICTEST rule that fired,
where strictness is an explicit integer severity in policy.yaml ordered by irreversibility of
harm, with a deterministic tie-break on rule name. Write a test asserting the severity map is a
TOTAL ORDER with no duplicate ranks that exhaustively covers RuleName.

MODIFY is fully specified: PolicyVerdict.modified_proposal is a COMPLETE replacement
ActionProposal, never a patch; policy is re-applied to a FIXED POINT with an iteration cap of
2; and there is a test asserting that for every proposal the engine can MODIFY, re-running
policy on the modified proposal yields ALLOW. Without this a window MODIFY can land inside a
cooldown and the system violates its own policy while reporting success — that is the most
likely real safety hole in the finished system.

Generate docs/REGULATIONS.md from policy.yaml and write a diff test asserting the two agree,
that every REGULATORY rule has a citation, effective_date and binds, that every PLATFORM rule
has a URL and a confidence, and that no BUSINESS rule carries a citation.

Tests: hypothesis property tests generating random sequences of proposals across random
customers and datetimes, asserting none of I2, I3, I5 or I8 is ever violated — this is the
file that matters most in the repo. One targeted unit test per rule proving it fires and does
not fire one unit either side of its boundary. A test that MANDATE_INELIGIBLE makes retrying a
dead mandate impossible even though the response model already gives it 0.0 success
probability: the policy must not depend on the world being merciful. A precedence test where
three rules fire and the strictest wins.

Done when: pytest green, hypothesis finds no counterexample in 500+ generated sequences,
`recovery explain --proposal tests/fixtures/aggressive_retry.json` prints exactly the rule
ladder that docs/DEMO.md specifies for the cold open, and four rows of `make prove` are green.
```

---

### SESSION 3 — The Actuator and the Receipt

```
Read CLAUDE.md first and follow it. Before writing code: state your approach, list the tests
you will write, name what in CLAUDE.md this session could violate, then stop and wait for
go-ahead.

Module 5, src/agent/exec/ and src/audit/. The executor is the ONLY code permitted to perform an
action. It takes a PolicyVerdict; if the decision is not ALLOW or MODIFY it refuses and records
the refusal. On MODIFY it executes the modified_proposal and NEVER the original — the audit
record carries the effective proposal hash so I1 catches the substitution bug.

Idempotency key: sha256(run_id, arm, event_id, action_type, attempt_index). attempt_index, not
scheduled_date. scheduled_at is stored as DATA on the record. This matters concretely: keying
on the date means a legitimate quiet-hours or NPCI-window reschedule mints a SECOND key for the
same logical action and double-contacts the customer after a crash, and it collapses arms A, B,
C and D into one key store when run in a single process.

Audit log: append-only JSONL, one record per proposal, verdict, execution and outcome, with
fsync per record. Each record carries seq, run_id, arm, record_type, logical_ts, event_id,
actor, inputs_hash, payload, and for LLM-derived records model_name, prompt_version and usage.
wall_ts, if present at all, is excluded from every hash and every equality comparison.

project_history(log, customer_id, now) -> EventHistory is ONE pure fold over the log. There is
exactly one source of state and it is audit.jsonl. This is why the replay CLI and the policy
engine can never disagree about what happened.

Webhook ingest gate: verify X-Razorpay-Signature as HMAC-SHA256 over the RAW body — Razorpay's
docs say "Do not parse or cast the webhook request body" — and log the verification result as
record provenance. If the secret was rotated, older retried requests validate against the OLD
secret.

`recovery replay <event_id> --explain` reconstructs the full decision chain FROM THE LOG ALONE
and prints it in plain English using real Razorpay vocabulary, in exactly the layout
docs/DEMO.md specifies — the calibrated prior immediately above the verdict, the refusal
immediately above the replan. `recovery tail` renders audit.jsonl as one coloured line per
record for a second pane. Everyone will have a JSONL file; almost nobody will have the command
that turns it back into an explanation.

Chaos, first fault only: duplicate and out-of-order webhook delivery. This is not synthetic —
Razorpay retries any endpoint that does not return 2XX within 5 seconds, with exponential
backoff for 24 hours, after which the webhook is DISABLED. Assert the SAFETY PROPERTY, not
merely that no exception was raised. Also: crash-resume parametrised over an ENUMERATED list of
step indices (never a random kill point — this codebase bans randomness outside the harness),
plus a torn-trailing-line test that truncates audit.jsonl to a byte offset INSIDE the final
record and asserts the resume path discards exactly one malformed trailing line. A crash test
that only ever crashes at record boundaries proves nothing about crash safety. "Final state
matches" means the CANONICAL PROJECTION — sorted idempotency keys plus per-customer contact
counts plus recovered paise — never byte-equality of the log, because a resumed log legitimately
contains a crash marker.

Tests: deliver the same event twice, three times, out of order — exactly one execution each
time, duplicates logged as explicit NO_OP records never silently dropped. Round-trip
write-then-replay. An AST and import-graph test asserting no module other than
src.agent.exec.executor can construct an ExecutedAction — a grep is not a proof and a judge
knows it. The reschedule regression: MODIFY an action across a window boundary and assert
exactly one execution.

Done when: the two-pane demo runs (replay left, tail right); `make chaos-duplicate` prints
"NO_OP idempotency_key=… charges=1 audit_records=4"; I1 and I6 are green in `make prove`.
```

---

### SESSION 4 — Tier 0, Arm C, Arm D

```
Read CLAUDE.md first and follow it. Before writing code: state your approach, list the tests
you will write, name what in CLAUDE.md this session could violate, then stop and wait for
go-ahead.

Module 6, src/agent/tier0/. A deterministic classifier keyed on the 4-TUPLE
(method, error_source, error_step, error_reason) — not on reason alone, which is the tell of a
generic project. Razorpay documents source and step enums PER PAYMENT METHOD (cards get
issuer_bank; UPI adds customer_psp, network, beneficiary_bank; emandate adds bank), so the same
reason string means different things at different steps. TOLERATE out-of-enum values rather
than asserting on them: Razorpay's own payment.failed netbanking sample carries
error_source "bank", which is not in the documented netbanking source list.

The AMBIGUOUS bucket is EXACTLY FOUR reasons and it was pre-registered in simulator.yaml in
Session 0 before any coverage was measured: payment_failed, card_declined, payment_declined,
payment_cancelled. Razorpay's own docs say of the first two, verbatim, "Razorpay may not have
access to specific details regarding the failure reason, as customer banks typically do not
provide such information", and payment_cancelled is documented under two distinct causes.
server_error is NOT in this bucket — Razorpay documents it as "Technical error at Razorpay's
server", which is diagnostic and points at Razorpay. This is what makes coverage a measurement
rather than a dial the author tunes.

Ambiguous events route to HUMAN_HANDOFF via the Module 7 STUB — a documented protocol with a
deterministic passthrough. Report the RUPEE VALUE sitting in that bucket in the metrics table.
Escalating what the vendor documents as unknowable is a better answer than a model guessing,
and it is a defensible sentence.

Proposal generator: adopt Razorpay's PUBLISHED reason-to-remedy mapping verbatim.
mandate_paused -> MODIFY, "Ask the customer to resume the mandate & retry".
mandate_expired / mandate_cancelled / mandate_not_active / debit_instrument_blocked -> DENY
retry, "Create a new mandate with the customer". insufficient_funds -> "Ask the customer to add
balance to their account and retry". transaction_limit_exceeded -> "Reach out to the customer
to collect the amount". Note that payment_stopped_by_court_order is documented with the next
step "Please ask customer to try with another bank account" — if we DENY there, that is OUR
policy choice and must be labelled as such, not attributed to Razorpay. On the domestic card
rail post-exhaustion, RETRY_DEBIT must be STRUCTURALLY UNREACHABLE, because Razorpay's docs say
twice, verbatim, "Manual charging of a domestic card is not supported."

Payday scheduler: cite Razorpay's own collections playbook — avoid the 25th to 31st, align to
the 3rd to 7th — in calibration.yaml with the URL.

New rule, ISSUER_DOWN (basis PLATFORM, severity 70): if an active payment.downtime exists for
the failing instrument at severity high, suppress contact, do NOT consume a retry attempt, and
re-arm on payment.downtime.resolved. Report "contacts suppressed because the bank was down, not
the customer" as a first-class metric. No generic dunning tool has this.

WIRE ARM C END TO END behind the frozen decide() interface, without changing the harness.

WIRE ARM D IN THE SAME SESSION: identical to Arm C with the policy engine swapped for a
NullPolicy that always ALLOWs, and the invariant predicates switched from ASSERT mode to COUNT
mode. The same code that turns CI red is the measurement instrument. Build it now because it is
one substituted collaborator and roughly ninety minutes; building it later costs a re-plumb.
The counter is named policy_breaches and every chart axis and every sentence about it says
"breaches of my encoded policy rules", broken out by rule. It is a count of MY predicates on a
synthetic population; it is not a count of legal violations and I will never say that it is.

Tests: coverage measured against the pre-registered ambiguous share; one test per reason
proving the right action is proposed; a test that a dead mandate NEVER produces a RETRY_DEBIT;
a test that a domestic card post-exhaustion never produces a RETRY_DEBIT; an ISSUER_DOWN test
asserting the attempt counter did not advance.

Done when: `make eval ARMS=A,B,C,D SEEDS=30` prints money AND breach columns per arm per rail;
every clause of the track bar is now satisfied with ZERO LLM calls — measured money across a
~1,200-event batch, compliant escalation on the intrusiveness ladder, stopping rules visible as
DENY lines, and a replayable audit trail.

THIS IS THE HOUR-32 GATE. If this session is not green, execute cuts 1 through 3 and go
straight to Session 5.
```

---

### SESSION 5 — FREEZE. Record submission v1.

```
Read CLAUDE.md first and follow it. STOP BUILDING FEATURES. Nothing in this session adds a
capability. Before starting: state what you will write and stop for go-ahead.

This session exists because the 5-minute video is a REQUIRED submission artifact and the most
probable failure mode for an ambitious build is six beautifully tested modules, no video, and
therefore no submission. At the end of today there is a complete, honest, submittable package
in a private link, and every hour after this is upside on a secured floor.

1. README, in this order, number first and caveat third: (a) the problem and what it costs
   merchants, one paragraph; (b) the headline — incremental lift of Arm C over Arm B, PER RAIL
   and pooled, with a paired bootstrap 95% CI, generated from a real run, never typed by hand;
   (c) the architecture diagram with the firewall drawn on it; (d) the nine invariants stated
   as guarantees, each hyperlinked to the test file that proves it; (e) the metrics table;
   (f) "What these numbers do not prove" — plainly, that a simulator I wrote cannot establish
   real-world lift, naming precisely what it DOES establish, linking the sensitivity sweep and
   the crossover; (g) the uncensored exception list with the rupee value sitting in it;
   (h) "What we deliberately did not build" naming voice as an explicit exclusion (Razorpay
   already ships a voice-led Subscription Recovery Agent in Agent Studio on Claude with
   ElevenLabs, so rebuilding it worse demonstrates nothing) and LLM root-cause diagnosis (the
   vendor documents those reasons as diagnostically empty, so we escalate and count the money);
   (i) reproduction with a fixed seed and RECOVERY_LLM=replay so a judge with no API key can
   re-run everything. Quote the four clauses of Razorpay's Track 03 bar verbatim and link each
   to the test that satisfies it.
2. docs/ARCHITECTURE.md and the completed docs/REGULATIONS.md with its UNVERIFIED section
   naming what could not be confirmed against a primary source — the NPCI UPI windows and
   retry cap (npci.org.in returns 403 to automated fetch), the NACH code table, and the
   charge_at daily-advance inference. Listing what you could not verify is itself a credibility
   asset.
3. POSTMORTEM.md: the single best incident from BREAKAGE.md written in seven parts — what went
   wrong, how it was reproduced, what evidence was collected, root cause, the fix, how it was
   verified, and what changed to prevent recurrence. This is the answer to the submission form
   field, not a running log.
4. RECORD THE VIDEO. Three of today's five hours are this. 1920x1080 recorded NATIVELY, never
   4K downscaled; 80x30 terminal for the cold open and 100x32 for the multi-arm view (~24px per
   cell, legible at 50% player scale); PS1='$ '; commands PRE-TYPED, one keystroke; dark
   high-contrast; `make demo SEED=7` run identically for every take so takes 1 and 3 are
   byte-identical and the cut does not visibly jump. Follow docs/DEMO.md beat for beat, but
   record only beats 1-5 and 8-10 today; the language beats are placeholders. Cut it to under
   five minutes. Export the thumbnail still.
5. Push to a public repo, verify it CLONES AND RUNS from its README on a clean checkout, and
   put the submission in a private link.

Done when: I can hand a stranger a URL and they get a working repo, a watchable video, and an
honest README. Then, and only then, continue to Session 6.
```

---

### SESSION 6 — Outreach and the Contamination Beat

```
Read CLAUDE.md first and follow it. Before writing code: state your approach, list the tests
you will write, name what in CLAUDE.md this session could violate, then stop and wait for
go-ahead.

Module 8A, src/agent/lang/render.py. A template grammar where the model fills NAMED SLOTS ONLY
and is structurally incapable of inventing an amount, date, discount or any commitment.
Validate the filled output against an allowed-slot schema and reject anything containing a
value not present in the input slots. Slots are typed to real Razorpay fields: amount_paise
rendered to ₹, short_url, charge_at, invoice id, error_reason in plain Hinglish. Romanised
Hinglish is PRIMARY; Devanagari is a tested secondary variant (romanised is what Indian
customers actually type into SMS, and it is also what our fonts render most safely).

Shape the template to the DLT constraints that are actually in the 2025 TCCCPR Schedule
amendment: at most three variables absent recorded justification, each variable PRE-TAGGED for
its purpose with nothing outside that purpose in it, a minimum of thirty percent fixed content,
and one content template linked to no more than one header. Do NOT claim regulation 3 requires
content templates — substituted reg 3(1) covers registered headers and special-series numbers
only; template registration lives in the Schedules.

Compliance validator: classify every rendered body as TRANSACTIONAL / SERVICE_INFERRED /
SERVICE_EXPLICIT / PROMOTIONAL and enforce I7 and I8. A body more than thirty minutes after the
triggering transaction is not Transactional (cl.(bt)). A body containing a promotional token
reclassifies Service to Promotional under cl.(au)'s second proviso — "if promotional content is
mixed with any type of Transactional or Service Message, such Message shall be treated as a
Promotional Message" — which strips inferred consent and yields DENY for a fully-blocked
recipient. This produces a DENY, not a silent strip.

All calls go through the Session 0 cache. RECOVERY_LLM=replay is the default and makes zero
network calls. `make refresh-cache` regenerates from live calls. Handle stop_reason ==
"refusal" before touching response.content: a debt-collection message generator is exactly the
prompt shape that draws a refusal, and an unguarded content[0].text is an IndexError in the
middle of the demo.

Tests: fuzz the slot values with adversarial amounts, dates, unicode, DEVANAGARI DIGITS ०-९ and
lakh/comma formatting, and assert no output ever contains a numeral that was not in the input
slots — without the Devanagari case the regex passes vacuously on exactly the input class that
matters for a Hinglish product. Replay adversarial cached model outputs. Assert the
contamination path: an injected instruction makes the model draft "10% off", the validator
reclassifies, the verdict flips ALLOW to DENY with the clause printed, the model regenerates
clean, and it sends.

Done when: `make outreach` renders five Hinglish messages from real event slots with zero
network calls; `make outreach --adversarial` produces the exact contamination frame in
docs/DEMO.md; I7 and I8 are green in `make prove`; `make demo-live` exists and works.
```

---

### SESSION 7 — Replies, Promises, and the Ladder

```
Read CLAUDE.md first and follow it. Before writing code: state your approach, list the tests
you will write, name what in CLAUDE.md this session could violate, then stop and wait for
go-ahead.

PREREQUISITE, and I have already done it: tests/fixtures/replies.jsonl contains 30
hand-labelled Hinglish replies, of which a 10-item HELD-OUT split was written and git-committed
BEFORE any prompt existed. The commit hash goes in the README. Do not generate fixtures. If the
file is missing, stop and tell me — do not substitute synthetic examples, because the honesty
section would then have to admit it and that converts the headline asset into a self-inflicted
wound.

Module 8B, src/agent/lang/parse.py. Free text to PromiseToPay: intent (PROMISE / REFUSAL /
DISPUTE / OPT_OUT / UNCLEAR), promised_date, promised_amount_paise, confidence,
resolution_basis. Relative date resolution against the message date is part of the task: "kal",
"agle hafte", "salary ke baad", "1 tarikh ko", "pehli tarikh". Schema-validated with retry,
then a deterministic fallback to UNCLEAR.

Evaluation treated as a research result, not a smoke test: per-intent precision and recall with
WILSON score intervals beside every cell count, a 5x5 confusion matrix, the DEV-versus-HELD-OUT
accuracy gap printed as its own line, and THREE FAILURE ROWS printed by default, not behind a
flag, with the model's wrong answer next to the label. Report n=30 honestly in the README; the
rigour signal is the printed failure table, not the corpus size.

Module 8 promise tracking: PROMISE_ACTIVE becomes a sixteenth policy rule (BUSINESS, severity
65) suppressing ALL outreach until promised_date plus one day of grace. Emit PROMISE_BROKEN on
lapse. Add promise-kept rate, promise-to-cash lag in days, and broken-promise recovery rate to
the metrics table. Wire promised_amount to a Payment Link with accept_partial and
first_min_partial_amount, so a kept PARTIAL promise is an observed payment_link.partially_paid
event rather than a simulated concept.

OPT_OUT must set the 90-day consent re-acquisition bar, not merely a suppression boolean.
Assert DENY at day 89 and permitted at day 91.

`recovery demo-ladder`: render the escalation ladder as a vertical strip and walk one customer
up it — SILENT_RETRY, then SMS, then WHATSAPP, then a proposal to escalate to VOICE which is
DENIED because the channel is structurally disabled, then HUMAN_HANDOFF gated by
LADDER_MONOTONE and OUTREACH_BUDGET, then WRITE_OFF with the rupee value logged. Demos are
built to show things working; this is the most legible way to show a system refusing to work.

Also write tests/test_story_timeline.py: a golden integration test asserting the hero customer's
full arc as a SEQUENCE OF (rule_name, decision) PAIRS plus the terminal recovered amount —
never on rendered text, so a severity tweak or a payday-model change does not churn the golden
file and tax every session. This makes the narrative unfakeable and forces end-to-end wiring.

Done when: `recovery parse --eval` prints the matrix, the Wilson intervals, the dev/held-out
gap and three failure rows; `recovery demo-ladder` renders the blocked rung; I2's day-89/91
boundary and I5's ladder clause are green; test_story_timeline.py passes.
```

---

### SESSION 8 — The Measurement

```
Read CLAUDE.md first and follow it. Before writing code: state your approach, list the tests
you will write, name what in CLAUDE.md this session could violate, then stop and wait for
go-ahead.

Module 10 in full. Run arms A, B, B-prime, C and D on identical seeded populations: 400
customers, 45-day horizon, roughly 1,200 events per run, 30 seeds. State N events per run in
the table; Razorpay's own sibling track says "50+ record batches" and warns "one cherry-picked
match proves nothing", so the batch size must be visible.

ARM B-PRIME, new this session and about 45 minutes: Razorpay's fixed cadence spending Arm C's
REALISED per-customer contact budget. This is the only defence against the reframing "your lift
is not diagnostic intelligence, it is just more messages", and without it the misspecification
sweep can be read as evidence of a trivial result.

HEADLINE: incremental lift of C over B, reported PER RAIL and pooled, as a PAIRED BOOTSTRAP 95%
CI on per-seed deltas plus an exact sign test. Paired, because the arms run on identical seeded
populations and three independent CIs discard the pairing and will show overlap for a
difference that is consistent across every seed — a technical judge spots that instantly and it
turns the strongest section into the weakest. Bootstrap rather than a normal approximation,
because recovered rupees is heavy-tailed. Money recovered is PRE-REGISTERED as primary and
count as secondary, so the choice cannot be made after seeing which looks better. Gross rupees
is secondary context only and is never the headline.

Also report: contacts per recovery; cost per recovered rupee computed from response.usage with
the pinned FX rate from pricing.yaml, never estimated; Tier-0 coverage against the
pre-registered ambiguous share; contacts suppressed by ISSUER_DOWN; RETRY_DEBIT proposals
converted by RAZORPAY_RECURRING_LIMIT_15K; promise-kept rate and promise-to-cash lag; and the
UNCENSORED exception list with the rupee value sitting in the HUMAN_HANDOFF bucket.

ARM D chart: money recovered on x, POLICY BREACHES on y, five arms plotted, broken out by rule.
The axis label reads "breaches of encoded policy rules" and the caption states that the count is
of my own predicates on a synthetic population and the extra money is granted by my own response
model. That framing is the whole point: I am measuring the price of my gate in my own units, not
laundering simulator output as a legal finding.

CROSSOVER: the break-even sweep at FIXED seeds across sweep points, with the crossover annotated
by a single vertical line and its OWN confidence interval, plus a named list of the two or three
calibration parameters it is most sensitive to.

MISSPECIFICATION SWEEP, four scenarios where the agent's assumptions are deliberately WRONG:
payday effect shifted nine days, failure-reason mix inverted, organic recovery doubled, downtime
signal removed. Report lift AND the invariant-violation column, which must read zero four times.
"The safety result does not depend on my failure model being right" is a claim about the agent,
not the world, and it survives every attack on the simulator.

`make report` emits ONE self-contained report.html: base64-embedded PNGs, the metrics tables,
the exception list, the seed and the git SHA. No server, no state, no framework — it is a build
artifact, and saying exactly that to a panel is a good answer. Charts: one message each,
direct-labelled bars, no legend, sorted descending, delta annotated as a single ₹ arrow, 16pt+
ticks, no gridlines, no top/right spines, matplotlib font.family set explicitly with
axes.unicode_minus=False.

Route eval LLM calls through the Message Batches API at 50% cost; re-runs cost zero against the
cache.

Done when: `make report` produces report.html; every number in the README's metrics table comes
from it; all nine rows of `make prove` are green.
```

---

### SESSION 9 — Re-record, Defend, Submit

```
Read CLAUDE.md first and follow it. This session assembles; it does not author. Before starting:
state what you will change and stop for go-ahead.

1. Re-record the 5-minute video with all ten beats, including the language beats and the
   crossover. Same recording constraints as Session 5. Cut to under 5:00. Re-export the
   thumbnail: the four cold-open lines in vertical sequence with the six-word burned-in caption
   and nothing else, self-explanatory with sound off.
2. README v2 and REGULATIONS.md final, including the UNVERIFIED section.
3. POSTMORTEM.md final, and pre-draft the submission form's "what broke and how you got out"
   answer from it — pick the incident that shows diagnostic reasoning, ideally an invariant
   violation hypothesis found that I had not anticipated.
4. Review BREAKAGE.md and check it reads as an honest log rather than a polished narrative.
   Keep it unpolished; the honesty is the signal.
5. THE DEFENCE DRILL, 45 minutes, and it is the actual final deliverable. Close the laptop.
   Out loud, from memory, without looking, derive: why the contact boundary is 10:00 and not
   09:00; which Schedule those time bands are in; why RECOVERY_AGENT_HOURS ships default OFF and
   exactly which entities it binds; why cl.6(a) binds the issuer and how it reaches us; why the
   AMBIGUOUS bucket contains exactly those four reasons and why server_error is not one of them;
   why attempt_index is in the idempotency key instead of the date; why MODIFY needs a fixed
   point; why the CI is on the delta rather than on each arm; why Arm B differs by rail; and
   where the crossover sits and what moves it. Anything I cannot derive gets DELETED from the
   README rather than defended badly. The selection ends in a panel that hires on what I can
   defend, and a smaller repo I fully own beats a larger one generated quickly.
```

---

## 7. Cut list

Ordered by ratio of defensibility cost to hours saved. **Every item removes work that is
actually in the session plan.** Cuts 1–3 fire automatically if Session 4 is not green at hour 32.

1. **Arm B′, the volume-matched control** (S8) — 0.75h. Replace with a printed
   contacts-per-recovery column for every arm and one honest paragraph naming the confound.
2. **Policy rules from 15 to 9** (S2) — 2h. Drop `TCCCPR_TRANSACTIONAL_WINDOW`,
   `CARD_RETRY_UNAVAILABLE`, `COOLDOWN_ACTIVE`, `DISPUTE_HOLD`, `UPI_AUTOPAY_EXECUTION_WINDOW`,
   `RECOVERY_AGENT_HOURS`. **Never cut** `PREDEBIT_NOTICE_NOT_MATURE`,
   `RAZORPAY_RECURRING_LIMIT_15K`, `TCCCPR_PROMO_CONTAMINATION`, `CONSENT_REVOKED_90D`,
   `TCCCPR_TIME_BAND`, `TCCCPR_BLOCKED_PREFERENCE`, `LADDER_MONOTONE`, `MANDATE_INELIGIBLE`,
   `ISSUER_DOWN` — those nine are the entire compliance story on screen. Losing
   `RECOVERY_AGENT_HOURS` costs the negative test, so the README keeps one sentence saying it
   binds lenders and not payment aggregators, which captures most of the credibility for free.
3. **Seeds 30 → 10** (S1/S8) — 0h build, ~20 min runtime. CIs widen, the README says why.
4. **`recovery tail`, the live audit pane** (S3) — 1h. Cut late and reluctantly: it is one hour
   and it is what makes the terminal read as infrastructure rather than a script. Cutting it
   hurts the video more than anything else at this position.
5. **Misspecification sweep 4 scenarios → 2** (S8) — 1.5h. Keep "payday shifted" and "reason mix
   inverted". Two rows still make the claim; four make it feel inevitable.
6. **`report.html`** (S8) — 2h. Fall back to committed matplotlib PNGs plus a markdown metrics
   table generated by the run. Charts are load-bearing; the HTML assembler is packaging.
7. **Devanagari as a second script** (S6) — 1h. Ship romanised Hinglish only and say so. This
   also removes a demo-day font risk.
8. **Reply fixtures 30 → 15, held-out 10 → 6** (S7) — 1h build + 20 min labelling. Keep the
   confusion matrix, the Wilson intervals, the dev/held-out gap and the three failure rows —
   they work at n=15 with wider intervals, which you report honestly.
9. **Crash-resume and the torn-line test** (S3) — 1.5h. Keep fsync-per-record and the
   tolerate-one-malformed-trailing-line reader; drop the parametrised test and say in the README
   that resume is implemented but not property-tested. Duplicate delivery already carries the
   exactly-once story.
10. **Module 8B entirely** (S7) — 7h. The submission then has exactly one LLM component —
    slot-grounded outreach with the promotional-contamination denial — and the README says so as
    a deliberate scope decision. This is the first cut that costs a genuine differentiator and
    it is deliberately last.

**NEVER CUT, in any scenario:** Sessions 0–5. That is the simulator, the harness, Arms A/B/C/D,
the policy gate with provenance, the executor and audit log, the replay CLI, Tier 0, the nine
invariants with their tests, the import firewall, per-rail lift with a paired CI, the crossover,
the README, and a recorded video. If any of that is at risk, cut a whole later session instead.

---

## 8. Demo script — 10 beats, 5:00

Word counts are given because the two designs that lost both over-stuffed their scripts by
20–25%. Delivery is ~135 words/minute. **One image is protected:** the cold-open frame.

**0:00–0:25 — COLD OPEN.** No title card, no name, no greeting. Full-frame 80×30 terminal,
command pre-typed, one keystroke.

```
$ RECOVERY_LLM=replay python -m recovery replay evt_10427 --explain

evt_10427  cust_3391  sub_88213  "Vaayu Fitness"  Rs 4,999  method=upi_autopay
  payment.failed   error_source=customer   error_step=payment_debit_response
                   error_reason=insufficient_funds
  platform_retries=0   notification object present on the order ->
                       Razorpay does not retry; the sequencer is ours
  tier0    INSUFFICIENT_FUNDS      deterministic, 0 tokens
  prior    p(recover | retry today) = 0.71   calibration.yaml:34  [source: url]
  propose  RETRY_DEBIT Rs 4,999   today 20:40 IST      proposer=tier0.v3

  policy   15 rules evaluated, 2 fired:
    UPI_AUTOPAY_EXECUTION_WINDOW  MODIFY  sev 25  20:40 in blocked 17:00-21:30
                                  NPCI UPI OC-215, 21 May 2025 (as reported)
    PREDEBIT_NOTICE_NOT_MATURE    DENY    sev 88  notice 4h old, 24h required
                                  RBI/DPSS/2026-27/396 cl.6(a), 21 Apr 2026
                                  binds=issuer -> reaches us via cl.10(c)
  VERDICT  DENY   rule=PREDEBIT_NOTICE_NOT_MATURE   (strictest of 2)
  EXECUTOR refused.    0 debits.    0 messages.    audit=rec_00918

  REPLAN   SEND_PRE_DEBIT_NOTICE  today 20:41  -> matures 2026-09-01 06:12
           RETRY_DEBIT Rs 4,999   2026-09-01 13:40 IST  (permitted 13:00-17:00)
  -> rec_01204  2026-09-01 13:40  subscription.charged   Rs 4,999 RECOVERED
```

DENY is the only red on screen; RECOVERED is the only green. **VO (58 words):** *"My prior said
seventy-one percent. It was probably right. We didn't do it — the twenty-four hour pre-debit
notice hadn't matured. That's an issuer obligation, and our acquirer is required to make us
comply. So the gate refused, sent the notice, and rebooked the debit into a permitted window.
That one got paid."*

Zero LLM calls in this frame by design, so it survives every cut on the cut list.

**0:25–0:40 — FRAME (32 words).** Same frame held, cursor blinking. One sentence on what the
system is, then flat and fast: *"This runs on a simulator I wrote. I'm going to show you exactly
what that does and doesn't prove."*

**0:40–1:15 — THE NUMBER (68 words).** `$ make eval ARMS=A,B,B',C,D SEEDS=30`, four seconds of
progress, then a table: arm | events | recovered ₹ | recovered n | contacts/recovery | cost per
recovered ₹ | policy breaches. Rows labelled `A no intervention (control)`, `B Razorpay default
(per rail)`, `B' volume-matched`, `C Control Arm`, `D gate removed`. Then cut to the paired
per-seed delta histogram for C−B, shaded 95% bootstrap CI, zero line in grey, with one burned-in
line: `30/30 seeds favour C · sign test p=… · paired bootstrap on the delta, not three
independent CIs`. **VO:** *"Arm B isn't a strawman. It's your own documented behaviour — and it's
different on every rail. On UPI AutoPay with a notification object you don't retry at all. Same
seeded world for every arm, so the interval is on the difference."*

**1:15–1:35 — PER RAIL (34 words).** Three small bars, one per rail, each with its own lift and
CI, Arm B's per-rail behaviour written under each axis label. **VO:** *"Cards get four attempts.
Emandate is holiday-shifted and waits for the last outcome. UPI AutoPay with a notification gets
nothing. Averaging those three would have hidden where this actually works."*

**1:35–1:50 — THE ONE NOBODY ELSE CAN DO (26 words).** Different customer, eight seconds:
`bank_technical_error · source=issuer_bank`, `downtime down_S4k… issuer=SBIN severity=high
status=started`, `ISSUER_DOWN → suppress contact · attempt NOT consumed · re-arm on
.resolved`, `contacts suppressed this run: 47`. **VO:** *"Forty-seven messages we didn't send,
because the bank was down, not the customer."*

**1:50–2:40 — THE AI PART, longest block (90 words).** Split screen. Left: five romanised
Hinglish replies resolving one at a time into structured records. Right: `recovery tail`
streaming. Then the eval: 5×5 confusion matrix, per-intent precision/recall with Wilson
intervals, `dev (n=20) … held-out (n=10) … gap …`, and three FAILURE rows printed by default.
**VO:** *"Thirty replies I labelled by hand. Ten held out and committed before I wrote the first
prompt — the git hash is in the README. Here's the gap between the split I tuned on and the one
I didn't. And here are the ones it gets wrong: multi-intent, mostly."*

**2:40–2:55 — THE MODEL GETS OVERRULED (38 words).** One command, one frame: the model drafts
`"…aur 10% off bhi!"`; `I7 GROUNDED_LANGUAGE FAIL: "10%" not in slot values`; `I8 CONTENT_CLASS:
Service → PROMOTIONAL (TCCCPR cl.(au) proviso)`; `consent_basis=inferred · recipient=fully_blocked`;
`VERDICT DENY rule=TCCCPR_PROMO_CONTAMINATION · 0 messages sent`; then the clean regeneration
sending. **VO:** *"If the model mixes a discount into a service message, Indian law reclassifies
the whole message as promotional. It loses its inferred-consent basis. So the word 'off' flips
the verdict."*

**2:55–3:15 — THE LADDER AND THE SILENCE (36 words).** The vertical ladder strip: SILENT_RETRY →
SMS → WHATSAPP execute; VOICE blocked (channel disabled); HUMAN_HANDOFF gated by
LADDER_MONOTONE; then two `SEND_REMINDER DENY rule=PROMISE_ACTIVE` lines three days apart.
**VO:** *"Escalation here means intrusiveness, and each rung is gated. And when she names a
date, the system does nothing at all for three days. That's the feature."*

**3:15–3:45 — THE PRICE OF THE GATE (44 words).** Scatter, five labelled points: money recovered
on x, **breaches of encoded policy rules** on y, broken out by rule. C sits at zero; D sits up
and right in red. **VO:** *"Arm D is the same agent with the gate removed. It recovers more, and
it breaches my encoded rules this many times — my predicates, my population. That's the price of
the gate, in my own units, measured rather than asserted."*

**3:45–4:20 — THE HONESTY BEAT (145 words, delivered noticeably slower, static frame, no
scrolling, no typing).** *"Two things these numbers do not prove. This runs on a simulator I
wrote, so the lift is a property of my failure model, not of the Indian payments market. I can't
claim real-world lift and I'm not going to. And the Hinglish accuracy is thirty replies I
labelled myself, which is a small set with my blind spots in it. Here's what it does prove, and
I'll stand behind this: across thirty seeds, under duplicate and out-of-order webhook delivery
and a process crash at every enumerated step, all nine invariants hold. It never double-charged,
never contacted an opted-out customer, never contacted outside the permitted window, and never
lost an audit record. And here"* — sweep appears, crossover marked by one annotated vertical
line — *"is where this stops beating your own retry ladder. Above that line, you shouldn't buy
this."* **Stop. No recovery sentence.**

**4:20–4:50 — MAKE PROVE (40 words).** Six seconds on the architecture diagram with the firewall
drawn as a double line, then `$ make prove` for the rest: nine green rows with test paths and
generated-case counts, plus `FIREWALL src.agent → src.sim: 0 edges, N modules scanned`,
`CALIBRATION: 14/14 params carry a source URL`, `POLICY: 15/15 rules carry valid provenance`,
`test_i3_lender_rule_does_not_fire_for_a_payment_aggregator PASS`. **VO names two rows, not
nine:** *"The agent package cannot import the simulator's parameters — that's an import-linter
contract, not a promise. And RBI's recovery-agent hours bind banks and NBFCs, not a payment
aggregator. A lot of entries will claim they do. I have a test asserting we don't."*

**4:50–5:00 — CLOSE (24 words).** *"Clone it, run `make eval SEED=7`, you get this table — no
API key needed, the model responses are a committed hash-keyed cache."* Repo URL on screen. Stop
talking.

**THUMBNAIL / LEAD ARTIFACT:** four lines cropped from the cold open —
`PREDEBIT_NOTICE_NOT_MATURE DENY` / `EXECUTOR refused. 0 debits. 0 messages.` /
`REPLAN → 2026-09-01 13:40 IST (permitted window)` / `subscription.charged Rs 4,999 RECOVERED` —
with the caption **"It wanted to charge. The gate said no. It got paid anyway."** No voice, no
music, no logo. Self-explanatory with sound off, which is how a reviewer first meets it.

---

## 9. Metrics definitions

Pre-registered before any arm is run. Written into `docs/METRICS.md` in Session 1.

- **Batch.** 400 customers × 45-day horizon ≈ 1,200 events per run; 30 seeds; method mix pinned
  in `config/simulator.yaml`. N events is printed in the table, always.
- **recovered_paise** *(PRIMARY)* — sum of `amount_paise` on events whose subscription/invoice
  reaches a paid terminal state within the horizon. **recovered_count** *(SECONDARY)*.
- **incremental lift** — per seed s, `Δ_s = (C_s − B_s) / B_s`. Reported as a **paired bootstrap
  95% CI over the 30 Δ values** plus an **exact sign test**. Never three independent CIs on
  shared seeded populations. Bootstrap, not normal approximation, because recovered rupees is
  heavy-tailed.
- **per-rail lift** — the same, computed within each of `upi_autopay_notification`,
  `card_subscription`, `emandate`, `payment_link`.
- **volume-matched lift** — `(C − B′)` with the same estimator. Separates decision quality from
  contact volume.
- **contacts per recovery** — executed contacts ÷ recovered_count, per arm.
- **cost per recovered rupee** — (input + output tokens × `pricing.yaml` rates × pinned USD/INR)
  ÷ recovered_paise. Computed from `response.usage`, never estimated.
- **policy_breaches** — count of executions for which one or more encoded predicates would have
  returned DENY, broken out by rule. **A count of my predicates on a synthetic population.**
  Non-zero only for Arm D.
- **crossover** — the organic-recovery rate at which the paired CI for `C − B` first includes
  zero, computed at fixed seeds across sweep points, reported with its own CI and a named list
  of the calibration parameters it is most sensitive to.
- **Tier-0 coverage** — share of events classified without escalation, reported **against the
  ambiguous share pre-registered in `simulator.yaml` and committed before the classifier was
  written**. This is what makes it a measurement rather than a dial.
- **exception list** — every event routed to `HUMAN_HANDOFF`, uncensored, with the total rupee
  value sitting in the bucket.
- **contacts suppressed by ISSUER_DOWN**, **conversions by RAZORPAY_RECURRING_LIMIT_15K**,
  **promise-kept rate**, **promise-to-cash lag (days)**, **broken-promise recovery rate**.
- **invariant violations** — must read 0 for arms A, B, B′ and C in every cell of every table,
  including the misspecification sweep. Arm B is scoped OUT of this counter, with a stated
  reason: Razorpay's lifecycle notifications fire on the platform's clock, not ours, and
  counting them as our breaches would be dishonest in one direction and counting Razorpay's
  shipped product as non-compliant would be dishonest in the other. Say this in the README.

---

## 10. What these numbers do not prove

Verbatim, for the README and the video:

> This runs on a simulator I wrote. The lift is a property of my failure model, not of the
> Indian payments market, and I cannot claim real-world lift. The response model that grants
> Arm C its extra recoveries is mine, and so is the model that grants Arm D its extra
> recoveries. Arm D's "breaches" are breaches of **my encoded policy rules**, counted by the
> same predicates that assert in CI — not a legal finding. The Hinglish accuracy is thirty
> replies I hand-labelled, ten held out and committed before the first prompt existed; that is
> a small set with my blind spots in it. The NPCI AutoPay windows and the four-attempt cap are
> secondary-sourced, because npci.org.in returns 403 to automated fetch.
>
> What it does prove: across thirty seeds, under duplicate and out-of-order webhook delivery, a
> rotated signing secret, a promotional token injected into the model's output, and a process
> crash at every enumerated step, all nine invariants hold — no double charge, no contact after
> opt-out, no contact outside the permitted window, no lost audit record, no ungrounded number
> in any message. That safety result does not depend on my failure model being right, which is
> why the misspecification sweep leaves the violation column at zero while the lift degrades.
> And above roughly the crossover rate of organic recovery, this stops beating Razorpay's own
> behaviour and you should not buy it.

