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
