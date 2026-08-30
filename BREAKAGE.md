# BREAKAGE.md

What actually broke, in the order it broke, unpolished. This file is a graded submission
field and the honesty is the signal. Format, one entry per break:

```
## <date> — <one-line symptom>
**Where:** file:line or command
**What I expected:** ...
**What happened:** ...
**Why:** the actual root cause, not the first plausible one
**Fix:** ...
**What it cost:** wall-clock
**What it changed about how I build:** the generalisable bit, or "nothing".
```

---

## 2026-08-30 — the guard that protects invariant I1 rejected the executor too

**Where:** `src/core/types.py`, `ExecutedAction.__post_init__`
**What I expected:** `sys._getframe(1)` inside `__post_init__` names the module that called
`ExecutedAction(...)`, so the guard admits `src.agent.exec.executor` and refuses everyone else.
**What happened:** it refused *everyone*, executor included, always reporting the caller as
`src.core.types`.
**Why:** `dataclasses` compiles the generated `__init__` with the *defining module's* globals.
`__post_init__` is called from that generated `__init__`, so frame 1 is always the module the
dataclass lives in. The guard was reading its own frame. Written in Session 0, never exercised,
because nothing constructed an `ExecutedAction` until Session 1.
**Fix:** `_calling_module()` walks up the stack until it leaves `src.core.types`, and the guard
was moved into a module-level `raise_if_not_executor()` so the executor can call it explicitly.
**Second bug found while fixing the first:** `_ALLOWED_CONSTRUCTOR` was an *annotated* class
attribute, which makes it a dataclass **field** — i.e. a constructor parameter. Any caller could
have passed `_ALLOWED_CONSTRUCTOR=("my.module",)` and walked straight through the guard. Now a
`ClassVar`.
**What it cost:** 20 minutes.
**What it changed about how I build:** a runtime guard that is never exercised by a test is not
a guard, it is a comment with a raise in it. The AST test in
`tests/arch/test_i1_executor_is_sole_actuator.py` is the half that actually holds; the runtime
half now has a *positive* test (executor can construct) as well as a negative one.

## 2026-08-30 — `make check-glyphs` red on the build machine, and it is right to be

**Where:** `make check-glyphs`
**What happened:** U+0915 DEVANAGARI KA and U+0966 DEVANAGARI ZERO resolve only to the
proportional FreeSans, so a Hinglish string breaks the 80-column frame. ₹ (U+20B9) is fine in
Adwaita Mono.
**Why:** `noto-fonts-extra` / `ttf-indic-otf` are not installed here and installing them needs
root, which this session does not have.
**Fix:** none yet. The check is deliberately left failing rather than downgraded to a warning —
the whole point of the gate is that it fails before the recording, not during it.
**Status:** OPEN. Blocks recording, blocks nothing else. `make demo-frame` renders correctly
because the cold-open frame is pure ASCII by design.

## 2026-08-30 — Arm B's SMS silently deduped against its own email

**Where:** `src/harness/arms.py::ArmB._card`, found by `no_ops=444` in the Session 1 smoke run
**What I expected:** Razorpay's Charge Failed notification goes out on email AND SMS, so two
executions.
**What happened:** 444 `NO_OP_DUPLICATE` records in one run, and the customer got the email only.
**Why:** `idempotency_key = sha256(run_id, arm, event_id, action_type, attempt_index)`. **Channel
is not in the key** — deliberately, and correctly, since it is frozen in CLAUDE.md. Two
`SEND_MESSAGE` proposals for the same event with the same `attempt_index` are therefore the same
logical action, and the second deduped. The key was right; Arm B was wrong to hand two distinct
contacts the same index.
**Fix:** Charge Failed is index 0 (email) and 1 (SMS); Halted is 2 and 3. They *are* two distinct
contacts, so two distinct indices is the model, not a workaround. Documented in the
`idempotency_key` docstring so the next decider does not walk into it.
**What it cost:** 15 minutes, and it was only visible because duplicates are logged as explicit
NO_OP records instead of being silently dropped. That design choice paid for itself in one session.
**What it changed about how I build:** a metric I did not expect to be non-zero is a bug report.
I had put `no_ops` in the accumulator as an afterthought.

## 2026-08-30 — every debit-driven recovery was missing from the eval table

**Where:** `src/agent/exec/executor.py::_record_result`
**What I expected:** Arm B's card ladder recovers money, and the money shows up in the table.
**What happened:** Arm B showed 425 recoveries when it should have shown ~630. The missing ones
were exactly the debit-driven ones.
**Why:** `src/harness/metrics.py::accumulate` keys every row on `payload["method"]` and skips a
record with no rail on it (`if not rail: continue`). The `OUTCOME` record written by the executor
did not carry `method`. Organic and contact-conversion recoveries were written by the *harness*,
which did carry it — so the table was plausible, self-consistent and wrong.
**Fix:** the executor threads `method` onto the outcome and opt-out records.
**What it cost:** 20 minutes. Caught because opt-outs read exactly 0 across 1,430 contacts, which
is a 0.4% event under the configured rate. The number that looked impossible pointed at the bug;
the number that looked plausible would not have.
**What it changed about how I build:** "skip the record if a field is missing" is a silent-loss
default. It should have raised.

## 2026-08-30 — the pre-debit notice clock was anchored to the wrong instant

**Where:** first found in `tests/invariants/test_i4_debit_eligibility.py`, and it was the TEST that
was wrong, not the rule
**What happened:** a notice 24 hours before `now` produced a DENY reading `notice 17h old`.
**Why:** cl.6(a) says "at least 24 hours prior to the actual charge / debit". The rule measures to
`proposal.scheduled_at`, which is right. The test measured from `now`, the decision instant, which
is not. With a 20:40 tick and a 14:00 scheduled debit the two differ by nearly seven hours.
**Fix:** the test anchors the notice to `SENT_AT`, and the test name now says
`..._at_least_24h_before_the_charge` so the distinction is in the name rather than in my head.
**What it cost:** 10 minutes.
**What it changed about how I build:** the `now` / `scheduled_at` split is the single most
confusable thing in this codebase, and it is confusable in *both* directions. Every time-window
test now names which instant it is measuring to.
