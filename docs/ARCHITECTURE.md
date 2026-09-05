# ARCHITECTURE.md

The shape of the thing, and the four boundaries a machine enforces.

---

## The picture

```
  seed ─▶ ┌────────────────────────────────────────────────────────────────┐
          │ M2  SIMULATOR                                      src/sim/    │
          │ ground truth the agent never sees: true cause · organic day ·  │
          │ reply text · P(pay | action, reason, days)                     │
          │ emits real payment.failed / subscription.* / payment.downtime.*│
          │ envelopes, error_* FLATTENED onto the payment entity, paise    │
          └──────────────────────┬─────────────────────────────────────────┘
  ════════ F I R E W A L L ══════╪══════════════════════════════════════════
   tests/arch/test_i9_sim_firewall.py — import-linter contract, 0 edges
                                 ▼
  ┌───────────────────────────────────────────────────────────────────────┐
  │ M3  HARNESS — the only clock, the only RNG          src/harness/      │
  │     one tick per logical day at 20:40 IST · 30 seeds                  │
  │     arms A B B′ C D, all through ONE code path · metrics accumulator  │
  └──┬────────────────────────────────────────────────┬───────────────────┘
     │ decide(event, customer, history, now, rng)     │ ActionPort
     ▼                                                │ (harness-side impl)
  ┌────────────────────────────────────────────┐      │
  │ ARM C DECIDER                  src/agent/  │      │
  │  M6 Tier-0, keyed on the 4-tuple           │      │
  │     (method, source, step, reason)         │      │
  │     ├─ ISSUER_DOWN → suppress, don't       │      │
  │     │  consume an attempt                  │      │
  │     └─ AMBIGUOUS (4 documented reasons)    │      │
  │        → M7 STUB → HUMAN_HANDOFF           │      │
  │  M8A slots → template grammar → body       │      │
  └────────────────────┬───────────────────────┘      │
                       │ list[ActionProposal]         │
                       ▼                              │
  ┌────────────────────────────────────────────┐      │
  │ M4  POLICY ENGINE       src/agent/policy/  │      │
  │     PURE · 17 rules · basis · citation ·   │      │
  │     clause · effective_date · binds ·      │      │
  │     integer severity (tested total order)  │      │
  │     ALLOW / MODIFY(full replacement) / DENY│      │
  │     re-run to a fixed point, cap 2         │      │
  └────────────────────┬───────────────────────┘      │
                       │ PolicyVerdict                │
            DENY ──────┴────── ALLOW / MODIFY         │
              │                    │                  │
      (refusal logged)   ┌─────────▼────────┐         │
                         │ M5  EXECUTOR     │─────────┘
                         │ THE ONLY ACTUATOR│
                         │ idempotency ·    │
                         │ fsync per record │
                         └─────────┬────────┘
                                   ▼
  ┌───────────────────────────────────────────────────────────────────────┐
  │  audit.jsonl  ───── THE ONLY STATE ─────                              │
  │  project_history(log, customer_id, now) → EventHistory                │
  │  recovery replay <id> --explain   │   recovery tail                   │
  └────────────────────┬──────────────────────────────────────────────────┘
                       ▼
  ┌───────────────────────────────────────────────────────────────────────┐
  │ M10 EVAL   paired bootstrap · sign test · per-rail lift · crossover ·  │
  │            Arm D breach counts · misspecification sweep               │
  │ M11 SURFACE   rich · recovery tail · make prove                       │
  └───────────────────────────────────────────────────────────────────────┘
```

## The four boundaries, and what enforces each

| # | Boundary | Enforced by | Not by |
|---|---|---|---|
| 1 | `src/agent/**` may not reach `src/sim/**`, **transitively** | an import-linter contract in `setup.cfg` plus `tests/arch/test_i9_sim_firewall.py`, which walks the import graph and prints the edge count | a naming convention |
| 2 | Only `src.agent.exec.executor` may construct an `ExecutedAction` | `tests/arch/test_i1_executor_is_sole_actuator.py` walks the **AST** of every module, plus a runtime guard with a *positive* test | a grep |
| 3 | Nothing outside `src/harness/` reads a clock or the global RNG | `tests/arch/test_no_wall_clock.py`, an AST sweep of the whole tree | code review |
| 4 | Every rule in `config/policy.yaml` satisfies the three-way provenance schema | `src/core/config.py` raises at load; `tests/unit/test_policy_provenance.py` and the generated `docs/REGULATIONS.md` diff | a comment |

A grep is not a proof, and a panel knows it.

## Module map

| # | Path | Owns |
|---|---|---|
| M1 | `src/core/` | Frozen dataclasses, closed enums. `Money = NewType("Money", int)` in **paise**. Tz-aware `datetime` only, `Asia/Kolkata`. Zero internal dependencies. |
| M2 | `src/sim/` | The world, and the ground truth the agent never sees. |
| M3 | `src/harness/` | The only clock and the only RNG. The day loop. The arm registry. Metrics. |
| M4 | `src/agent/policy/` | `decide_policy()` — pure. 17 rules, integer severity total order, MODIFY to a fixed point. |
| M5 | `src/agent/exec/`, `src/audit/` | The only actuator. Idempotency, fsync'd append-only JSONL, the `project_history` fold, `replay --explain`. |
| M6 | `src/agent/tier0/` | 4-tuple classifier, bounded proposal generator, payday scheduler. |
| M7 | `src/agent/diagnose/` | **Documented stub.** Protocol + deterministic passthrough. See `docs/DECISIONS.md` D1. |
| M8 | `src/agent/lang/` | Template grammar (`render.py`, I7/I8) and reply parsing (`parse.py`). |
| M9 | `src/llm/` | Anthropic client + content-addressed response cache. `RECOVERY_LLM=replay` is the default. |
| M10 | `src/eval/` | Paired bootstrap, sign test, per-rail lift, the generated `docs/RESULTS.md`. |
| M11 | `src/ui/` | `rich` renderer, `recovery tail`, `make prove`, the generated `docs/REGULATIONS.md`. |
| M12 | `tests/chaos/` | Duplicate delivery, rotated signing secret, crash-resume at enumerated indices, torn trailing line. |

## Three design decisions worth defending

**The idempotency key is `sha256(run_id, arm, event_id, action_type, attempt_index)` and
`scheduled_at` is deliberately NOT in it.** Keying on the scheduled date means a legitimate
quiet-hours or NPCI-window reschedule mints a *second* key for the same logical action and
double-contacts the customer after a crash. `arm` is in the key so that running five arms in one
process cannot collapse them into a single key store.
`test_a_reschedule_across_a_window_boundary_executes_exactly_once` is the regression.

The trap that comes with it: **`channel` is not in the key either**, so a decider that wants to
send an email and an SMS about the same event must give them different `attempt_index` values.
Arm B fell into this and the SMS silently deduped against the email. See `BREAKAGE.md`.

**There is exactly one source of state and it is `audit.jsonl`.** `EventHistory` is produced by
one pure fold, `project_history(log, customer_id, now)`. The policy engine's view of the past and
`recovery replay`'s reconstruction are the *same function*, so they cannot drift. Crash resume
falls out of this for free: the run re-executes from day 0 and the sink verifies each replayed
record against the log before skipping it, which asserts more than "it finished" — it asserts the
replay produced the same thing, record by record.

**`MODIFY` is a complete replacement proposal, never a patch.** Rules are evaluated in
descending severity against a running candidate, then the whole engine is re-applied to a fixed
point with an iteration cap of 2. Without that, a window MODIFY can land inside a cooldown and
the system violates its own policy while reporting success — the most likely real safety hole in
a system shaped like this one. `test_re_running_policy_on_a_modified_proposal_yields_allow` is
the proof, and the severity ordering (cooldown at 45, above both window rules) is why a
reschedule can only ever move an action *later*.
