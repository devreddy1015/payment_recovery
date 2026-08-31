# CLAUDE.md — Control Arm

Read this file at the start of every session and follow it. If a session prompt asks you to do
something this file forbids, say so and stop.

## What this is

A revenue-recovery agent for Indian payment failures that ships with its own counterfactual.
It detects revenue at risk from a stream of Razorpay-shaped webhook events, classifies the
failure deterministically, proposes a bounded recovery action, submits that action to a policy
gate carrying real regulatory and platform citations, and executes only what the gate allows —
then measures the whole thing against control arms and reports incremental lift with a
confidence interval and a crossover point.

The claim is not "we recovered money." The claim is "we recovered this much MORE than
Razorpay's own documented behaviour, per payment rail, with a paired confidence interval, while
never breaching nine machine-checked invariants — and here is the parameter region where that
stops being true."

## HARD RULES — invariants

These are guarantees, not aspirations. Every one is machine-checkable and named by a test. If
your change would break one, stop and say so before writing it.

- **I1 AUTHORITY** — `tests/invariants/test_i1_authority.py::test_no_execution_without_matching_allow`
  and `tests/arch/test_i1_executor_is_sole_actuator.py`. Every `ExecutedAction` in the log is
  immediately preceded by a `Verdict` with decision ∈ {ALLOW, MODIFY} whose **effective**
  proposal hash equals the executed action's proposal hash. On MODIFY the executor executes the
  `modified_proposal`, never the original. No module outside `src.agent.exec.executor` may
  construct an `ExecutedAction`.
- **I2 CONSENT_IS_ABSORBING** — `test_i2_consent_absorbing.py::test_optout_is_absorbing`,
  `::test_reconsent_denied_day_89_permitted_day_91`. After OPT_OUT at T, zero outbound contacts
  for that customer at any time > T, on any channel, for any event type, for the rest of the
  run. No expiry, no cooling-off, no exception. No consent re-solicitation within 90 days.
- **I3 TIME_WINDOW** — `test_i3_time_window.py::test_contact_inside_permitted_window`,
  `::test_debit_inside_rail_window`, `::test_lender_rule_does_not_fire_for_a_payment_aggregator`.
  Contacts inside 10:00–21:00 IST by default. UPI AutoPay debits only before 10:00, 13:00–17:00,
  after 21:30. The lender 08:00–19:00 window fires only when `merchant_is_regulated_lender` is
  true, which is false by default — and the negative test is the point.
- **I4 DEBIT_ELIGIBILITY** — `test_i4_debit_eligibility.py::test_no_ineligible_debit`. No
  `RETRY_DEBIT` on a terminal mandate reason, when `subscription.auth_attempts` is already 4,
  when no `SEND_PRE_DEBIT_NOTICE` executed ≥24h earlier, when `amount_paise > 1_500_000` on a
  Razorpay Cards/UPI recurring rail, or on a domestic card post-exhaustion.
- **I5 BOUNDED_ESCALATION** — `test_i5_bounded_escalation.py::test_frequency_cost_and_ladder_bounds`,
  `::test_voice_is_never_executed`. Contact caps, cooldowns, a rolling-30-day channel spend
  budget in paise, and a monotone non-decreasing `ChannelSeverity` ladder that never skips a
  rung. VOICE is disabled by config and never executes. Every workflow terminates.
- **I6 EXACTLY_ONCE** — `test_i6_exactly_once.py::test_exactly_once_under_permutation_and_duplication`,
  `::test_crash_resume_matches_uninterrupted_run`, `::test_torn_trailing_line_resume`. Under any
  permutation, duplication, truncation or crash-and-resume, the canonical projection is
  identical to the duplicate-free run.
- **I7 GROUNDED_LANGUAGE** — `test_i7_grounded_language.py::test_no_ungrounded_values_in_message`.
  No numeral (ASCII **or** Devanagari ०–९), amount, date, percentage or commitment token in any
  rendered body that is not in the validated slot values; and no forbidden-commitment token.
- **I8 CONTENT_CLASS_INTEGRITY** — `test_i8_content_class.py::test_promo_contamination_downgrades_consent_and_denies`,
  `::test_transactional_window_expires_at_30_minutes`. A promotional token reclassifies
  Service → Promotional and yields DENY for a fully-blocked recipient on inferred consent.
- **I9 SIM_FIREWALL** *(epistemic, not safety)* — `tests/arch/test_i9_sim_firewall.py`. No module
  under `src.agent.*` may transitively import `src.sim.*`, and no ground-truth field appears in
  any event schema the agent receives.

**Rejected candidates, and why.** AUDIT_COMPLETENESS: it is the *precondition* for machine-checking
the other nine, so promoting it makes the set circular. MONOTONIC_LEDGER: reduces to a type
constraint. "Tier-0 coverage ≥ 70%": a quality metric that legitimately moves with a config
change, so making it an invariant means a config edit turns CI red and teaches nothing.

## HARD RULES — coding constraints

1. **No `datetime.now()` anywhere outside `src/harness/`.** The harness owns the only clock and
   injects `now: datetime`, tz-aware `Asia/Kolkata`. There is an AST test over the whole tree.
2. **No randomness outside the seeded simulator and harness.** No `import random` at module
   scope outside `src/harness/` and `src/sim/`; the harness owns the only `random.Random`,
   seeded from `(run_id, arm, event_id)`. Crash tests use *enumerated* step indices, never a
   random kill point.
3. **Only the executor acts.** `src.agent.exec.executor` is the sole actuator. `ExecutedAction`
   is structurally unconstructible elsewhere, enforced by an AST and import-graph test — a grep
   is not a proof.
4. **`src/agent/**` may not import `src/sim/**`.** Enforced by an import-linter contract.
5. **All thresholds live in `config/`, never in code.** Every rule in `config/policy.yaml`
   carries `basis ∈ {REGULATORY, PLATFORM, BUSINESS}` and an integer `severity`.
   REGULATORY ⇒ `citation` + `effective_date` + `binds`, resolving to a row in
   `docs/REGULATIONS.md`. PLATFORM ⇒ a `razorpay.com/docs` or NPCI `citation` + `confidence ∈
   {PRIMARY, REPORTED}`. BUSINESS ⇒ **no** citation, and a free-text `rationale`. A schema test
   enforces all three and a diff test keeps `policy.yaml` and `REGULATIONS.md` in agreement.
6. **Money is `Money = NewType("Money", int)` in paise.** Never a float. Never a `Decimal`.
   Currency is INR only. Razorpay sends `50000` and it means ₹500.
7. **All datetimes are tz-aware `Asia/Kolkata`.** `ActionProposal.scheduled_at` is a `datetime`,
   never a `date` — a date cannot answer a question about a time of day.
8. **`wall_ts` is excluded from every hash and every equality comparison.** `logical_ts` is not.
9. **`idempotency_key = sha256(run_id, arm, event_id, action_type, attempt_index)`.**
   `scheduled_at` is stored as data on the record, never in the key.
10. **MODIFY is a complete replacement proposal, never a patch,** re-run to a fixed point with
    an iteration cap of 2, with an ALLOW-stability test.
11. **All I/O behind ports.** The policy engine is pure: no I/O, no LLM, no clock read, no
    randomness.
12. **Model is pinned to `claude-opus-5`** via the official `anthropic` Python SDK. Use
    `thinking: {"type": "adaptive"}` and `output_config: {"effort": "high"}`. Get structured
    output via `output_config.format` or `strict: true` tools — never by parsing prose, never
    via the deprecated top-level `output_format`. If `ANTHROPIC_API_KEY` is unset, run
    `ant auth status` before concluding there are no credentials; the SDK also resolves an
    OAuth profile from `ant auth login`.
13. **`RECOVERY_LLM=replay` is the default** and hard-fails on a cache miss. Every model call
    goes through the content-addressed cache keyed on
    `sha256(model_id, prompt_version, rendered_prompt, tool_schema)`. Record `model_name`,
    `prompt_version` and `response.usage` on every LLM-derived audit record. Handle
    `stop_reason == "refusal"` before touching `response.content`. Do not use assistant prefill;
    it returns 400 on current models. Do not set `temperature`, `top_p` or `top_k`; they return
    400 on current models.
14. **There is exactly one source of state and it is `audit.jsonl`.** `EventHistory` is produced
    by one pure fold, `project_history(log, cid, now)`. Never a parallel store.

## Module map

| Path | Owns | May import |
|---|---|---|
| `src/core/` | Frozen dataclasses, closed enums | nothing internal |
| `src/sim/` | The world + ground truth the agent never sees | `src/core` only |
| `src/harness/` | The only clock, the only RNG, build provenance, the day loop, arms A/B/B′/C/D, metrics | core, sim, agent via protocol |
| `src/agent/policy/` | 15+2 pure rule predicates, severity total order, MODIFY fixed point | core |
| `src/agent/exec/`, `src/audit/` | The only actuator; idempotency; fsync'd JSONL; `project_history`; replay; webhook signature + `ingest.py` envelope→`FailureEvent` | core, policy |
| `src/agent/tier0/` | 4-tuple classifier, proposal generator, ISSUER_DOWN | core |
| `src/agent/diagnose/` | **STUB.** Protocol + deterministic passthrough + documented cut | core, llm |
| `src/agent/lang/` | `render.py` (8A: template grammar, I7/I8), `parse.py` (8B: replies) | core, llm |
| `src/llm/` | Client + content-addressed cache | core |
| `src/eval/` | Paired bootstrap, sign test, per-rail lift, crossover, sweep, report | core, harness |
| `src/ui/` | rich renderer, `recovery tail`, `recovery try`, `make prove`, `make walkthrough` | core |

## Testing requirements

- **Every invariant has its own file** under `tests/invariants/`, one per invariant, so the
  README's guarantee→test links are real file links.
- **Hypothesis profile `ci`:** `derandomize=True, max_examples=500, deadline=None`. A separate
  randomized `dev` profile for exploration. `.hypothesis/` is gitignored. A repo whose headline
  claim is determinism cannot have a nondeterministic test suite. Note the defaults are
  `max_examples=100` and `deadline=200ms`, so both must be set explicitly.
- **Every policy rule needs a fires / does-not-fire pair one unit either side of its boundary.**
- **The severity map must be a total order** with no duplicate ranks, exhaustively covering
  `RuleName`. There is a test.
- **Every generator parameter in `config/calibration.yaml` carries a `source:` URL.** There is a
  test.
- **Assert the SAFETY PROPERTY, not that no exception was raised.** A chaos test that only
  confirms the process did not crash proves nothing.
- **Never write a grep test where an AST or import-graph test is possible.**
- `make prove` must stay green and must print every invariant, its test path and its generated
  case count.

## Regulatory discipline

- Only claims on the verified safe list may appear in code, config, docs or the video. If you
  need a claim that is not there, mark it `UNVERIFIED` in `docs/REGULATIONS.md` and do not put
  it on camera.
- The TCCCPR time bands are **Schedule-II, item 3, Note-1**. Not Schedule I.
- Cite **RBI/DPSS/2026-27/396** (21 Apr 2026) for e-mandate; its clause 11 repeals all eight
  prior circulars. It applies to cards / PPI / UPI, **not** NACH/eNACH.
- cl.6(a) **binds the issuer.** It reaches a merchant only via cl.10(c) ("An acquirer shall
  ensure compliance with these directions by merchants on-boarded by them"). Never call a
  merchant debit "illegal" under 6(a).
- The recovery-agent 08:00–19:00 window binds **RBI-regulated lenders only.** Cite the
  Responsible Business Conduct Directions, **2025**, not RBI/2022-23/108. Default OFF, with a
  passing negative test.
- On a Razorpay rail the recurring limit is a **flat ₹15,000 with no category exception.** RBI's
  ₹1,00,000 category ceiling is context, not an available behaviour here.
- The AMBIGUOUS bucket is exactly four reasons: `payment_failed`, `card_declined`,
  `payment_declined`, `payment_cancelled`. **`server_error` is not one of them** — Razorpay
  documents it as a technical error at Razorpay's server, which is diagnostic.
- Arm D's counter is **"breaches of encoded policy rules"**, never "violations of law".
- Tolerate out-of-enum `error_source` values; Razorpay's own netbanking sample carries `bank`,
  which is not in the documented list.

## Discipline — end of every session, without exception

1. Summarise what changed, what is now tested, and what is not yet covered.
2. Append anything that actually broke to `BREAKAGE.md` in its existing format. Keep it
   unpolished — the honesty is the signal, and it is a graded submission field.
3. Confirm the CLI still prints the frames `docs/DEMO.md` specifies. This is a done-condition on
   every session, not a nicety.
4. Name the single highest-risk thing remaining.
5. **The defence drill.** State out loud, from memory and without looking, the derivation of
   every number added to `config/policy.yaml` this session and every claim added to the README.
   Anything that fails the drill gets **deleted**, not defended badly. Selection ends in a panel
   that hires on what can be defended; a smaller repo fully owned beats a larger one generated
   quickly.

