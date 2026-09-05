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

## 2026-08-30 — the resume sink let the re-run read its own future

**Where:** `src/audit/jsonl.py::JsonlSink.__init__`, caught by
`test_crash_resume_matches_uninterrupted_run[91]`
**What I expected:** re-run from day 0 into a sink that already holds the pre-crash records;
each replayed record is verified against the log and skipped; the run continues past the crash
point.
**What happened:** `ResumeMismatch: replay diverged at seq 71: log has PROPOSAL rec_00071
(evt_10050), replay produced EVENT_OBSERVED rec_00071 (evt_10020)` — the resumed run diverged
from a log it had itself produced, deterministically, at the same seed.
**Why:** on open I indexed **all** the replay records into `_by_customer` immediately. So
`project_history` at day 2 of the re-run returned contacts from day 9. The decider saw its own
future, decided differently, and emitted a different record stream. The determinism claim was
fine; the *visibility* was not.
**Fix:** the replay records are not indexed at open. `append` indexes each one as it is
consumed, so the sink's visible state advances in lockstep with the replay cursor, and
`records()` returns only the consumed prefix.
**What it cost:** 25 minutes.
**What it changed about how I build:** I had been thinking of the log as a *store*. It is a
*tape*. Anything that reads it has a position, and handing a reader the whole tape is the same
class of bug as leaking test labels into training — it just looks like an optimisation.

## 2026-08-30 — a crash test whose kill point fell off the end of the log

**Where:** `tests/invariants/conftest.py`, kill index 400
**What happened:** `DID NOT RAISE SimulatedCrash` for the largest enumerated kill index.
**Why:** the reduced world I built for speed (24 customers x 12 days) produced 188 records, and
`config/chaos.yaml` enumerates a kill at record 400. The test passed for four indices and
silently stopped testing anything for the fifth.
**Fix:** the reduced world is 60 customers x 24 days (807 records) and the `tiny` fixture now
asserts that the largest enumerated kill index lands inside the run.
**What it cost:** 10 minutes.
**What it changed about how I build:** a fault-injection test needs an assertion that the fault
was actually injected. "The system survived" and "the system was never attacked" produce the
same green tick.

## 2026-08-30 — ISSUER_DOWN was dead code wearing a passing test

**Where:** `src/sim/spec.py`, found by `supp=0` in the first four-arm run
**What I expected:** some contacts suppressed because a bank outage was open.
**What happened:** zero, in a whole 45-day run, across every seed. Every unit test for the rule
passed, because every unit test handed it a downtime I had constructed to overlap.
**Why:** the world generated 6 downtimes and ~136 outage failures **independently**. A
`bank_technical_error` for issuer PUNB on day 12 and a UPI downtime for issuer SBIN on day 30
never coincide, so the correlation the rule keys on did not exist in the data. The rule was
correct and unreachable.
**Fix:** downtimes are generated FIRST and an outage failure is placed *inside* an open window
for its own rail, inheriting that window's instrument. `events_per_run` went 6 → 24, which is
roughly one outage every other day across four rails and is not a busy day on any real feed.
Added `test_the_run_reports_suppressed_contacts_as_a_first_class_number`, which fails if the
rule never fires in a whole run.
**What it cost:** 30 minutes.
**What it changed about how I build:** unit tests prove a predicate is *correct*. They cannot
prove it is *reachable*. Every rule that is supposed to fire in production now has one test that
runs the whole system and asserts it fired at least once.
**Also honest:** the number is 10 per seed, not hundreds, and I am reporting 10. The harness
takes one decision instant per day, so the rule can only suppress an outage still open at 20:40.
I changed `docs/DEMO.md`, which had a hard-coded 47 from the plan, to read the number off the run.

## 2026-08-30 — loosening one rule quietly broke the termination argument

**Where:** `config/policy.yaml` `OUTREACH_BUDGET.exempt_from_count`, caught by
`test_every_workflow_terminates`
**What happened:** exempting the mandatory cl.6(a) pre-debit notice from the discretionary
contact cap made a previously-failing proposal pass, and the invariant test that asserted "after
the cap, nothing gets through" went red.
**Why:** the test was encoding the termination argument as *"the count cap blocks everything"*.
Once one action type is exempt, that argument is false — and it was false in a way that mattered,
because an unbounded stream of notices would be a real harassment hole.
**Fix:** the argument was restated rather than the test relaxed. Termination now rests on three
things and each has its own test: discretionary contacts are capped; the **rolling spend cap**
bounds *all* contacts including exempt ones; and Tier 0 writes off at 21 days. Plus an empirical
test over a full Arm C run asserting every case old enough reaches a terminal state.
**What it cost:** 25 minutes, and one further failure when I forgot `HUMAN_HANDOFF` is also a
terminal state — 121 cases "never terminated" because they had been escalated to a human.
**What it changed about how I build:** this is the only rule I loosened in the whole build, I
did it while investigating why Arm C was losing the card rail, and it moved that rail from
-47.4% to -45.4%. It did not rescue the number. If it had, I would have had to ask much harder
whether I was fixing a mis-calibration or shopping for a result. Recording the before/after in
`docs/METRICS.md` was the way to keep that question answerable later.

## 2026-08-30 — the sixteenth rule silently invalidated the protected frame

**Where:** `docs/DEMO.md`, `tests/fixtures/cold_open.json`, caught by `test_explain_frame.py`
**What happened:** enabling `ISSUER_DOWN` in Session 4 made the cold open print
`16 rules evaluated`, while the video script and the committed fixture both said 15.
**Why:** the count is real output and the script was a literal. Nothing was wrong with the code.
**Fix:** updated both, and the test that diffs the CLI frame against `docs/DEMO.md` is what
caught it before a recording did.
**What it cost:** 5 minutes.
**What it changed about how I build:** this is the whole reason "the CLI prints the frame
DEMO.md specifies" is a done-condition on every session rather than a check before recording. It
would have been found in a studio otherwise, at the cost of a whole take.

## 2026-08-30 — my own I7 implementation had the exact bug I7 exists to catch

**Where:** `src/agent/lang/render.py::_devanagari_numerals`, caught by
`test_devanagari_digits_are_caught`
**What I expected:** `numerals_in("Rs ४,९९९")` returns `{"4999"}`.
**What happened:** it returned `{"4", "999"}`.
**Why:** the ASCII path used `[\d,.]*` and handled group separators. The Devanagari path was a
character-by-character scan that broke the run at the comma. So `४,९९९` became two tokens, the
validator compared `4` and `999` against slot values containing neither, and the real number
`4999` was never checked at all. The failure was in the *comparison*, not the detection — the
worst kind, because the validator still fired, just on the wrong tokens.
**Fix:** a regex over the Devanagari digit class that includes separators, exactly mirroring the
ASCII path.
**Second bug found while fixing the first:** `_normalise_number` stripped the decimal point
along with the commas, so `Rs 4.50` and `Rs 450` normalised to the same token. A body could have
stated an amount a hundred times the real one and been reported as grounded. `rupees()` emits a
paise fraction whenever it is non-zero, so this was reachable, not hypothetical. Group separators
are noise; the decimal point is not.
**What it cost:** 20 minutes.
**What it changed about how I build:** the plan told me the Devanagari case exists so the test
does not pass vacuously. It turned out the Devanagari case exists because the *implementation*
is wrong by default — every "handle unicode too" path I write is a second implementation of the
ASCII one, and second implementations drift. The fix was to make the two paths the same shape,
not to add a third test.

## 2026-08-30 — the DLT variable cap deleted a feature I liked

**Where:** `src/agent/lang/render.py::TEMPLATES`
**What happened:** all six templates failed `check_dlt` with "4 variables, max 3 without
recorded justification".
**Why:** I wrote them with `{name}` as well as `{merchant}`, `{amount}` and `{reason}`, because a
personalised dunning message reads better. The 2025 TCCCPR Schedule amendment caps content
templates at three variables absent recorded justification.
**Fix:** the personalisation came out. "It converts better" is not a recorded justification.
**What it cost:** 10 minutes, and a slightly worse message.
**What it changed about how I build:** this is the first time a compliance constraint in this
repo removed a capability rather than merely re-timed one, and I nearly wrote the justification
instead of deleting the variable. A template set that happened to satisfy the rule would not
have demonstrated anything; one that had to be cut down does.

## 2026-08-30 — PROMISE_ACTIVE had unit tests and no path to firing

**Where:** `src/sim/spec.py`, found by `PROMISE_ACTIVE refusals: 0` after wiring the rule
**What I expected:** some outreach suppressed because a customer had named a date.
**What happened:** zero, in a whole run, with the rule enabled and every unit test green.
**Why:** the world drew each reply from a pool keyed **only on the failure reason**. A customer
told "your mandate is dead" could reply about their mandate and nothing else, so no reply in the
entire world ever parsed as a promise. The rule was correct and unreachable — the same shape as
the ISSUER_DOWN bug two sessions earlier, and I did not recognise it until I saw the zero.
**Fix:** replies are drawn by INTENT first (promise / refusal / dispute / opt-out / unclear) and
only then flavoured by reason, because what someone says when chased is largely independent of
why the payment failed. 458 refusals in the next run.
**What it cost:** 25 minutes.
**What it changed about how I build:** twice now, a rule has passed every unit test while being
structurally unreachable in the world. Unit tests prove a predicate is *correct*; only a
whole-run assertion proves it is *reachable*. Both ISSUER_DOWN and PROMISE_ACTIVE now have one.

## 2026-08-30 — the promise-kept rate came out at 0.03 against a calibrated 0.58

**Where:** `src/sim/world.py::_contact`
**What happened:** with promises finally firing, the observed promise-kept rate was 0.03. The
calibration says 0.58.
**Why:** the world drew the REPLY and the CONVERSION independently. A customer could be modelled
as saying "kal kar dunga" on a contact that did not convert, so the promise was recorded and the
payment never scheduled. Most promise-replies were attached to non-engaging customers.
**Fix:** engagement comes first and the reply IS the engagement. A customer who does not engage
sends no reply at all; one who does sends theirs, and what happens next depends on what she
said — a promise pays on the named date iff `promise_kept`, a refusal or dispute pays nothing.
Observed rates then landed at 0.70 / 0.57 / 0.42 across arms, around the calibrated 0.58.
**What it cost:** 20 minutes.
**What it changed about how I build:** a calibrated parameter is also an ASSERTION about the
world, and comparing the observed rate to it is free. Every ground-truth rate in
`calibration.yaml` should have a test that the world actually produces it; two of them did not.
**Side effect worth stating plainly:** this fix moved Arm C from -4.3% pooled to -1.3%, and UPI
AutoPay from +32.2% to +41.4%. I did not go looking for it — I went looking for why a metric
disagreed with its own calibration — but the numbers in the README moved because of it, and the
generated `docs/RESULTS.md` plus the two tests that diff the README against it are what made
that visible rather than silent.

## 2026-08-30 — a human collections agent could phone a customer who had opted out

**Where:** every rule gated on `ctx.is_contact`; found by `src/eval/verify.py`, not by any test
**What happened:** the new log-level verifier reported Arm C at 101 violations — 100 over the
contact cap and **one contact after an opt-out**. Every invariant test was green.
**Why:** `CONTACT_ACTIONS` is `{SEND_PRE_DEBIT_NOTICE, SEND_MESSAGE, SEND_PAYMENT_LINK,
SEND_REAUTH_LINK}`. `HUMAN_HANDOFF` is not in it — reasonably, since a handoff is not a message.
But `HUMAN_HANDOFF` *is* rung 4 on the intrusiveness ladder, so `LADDER_MONOTONE` governed it
while `CONSENT_REVOKED_90D`, `OUTREACH_BUDGET`, `COOLDOWN_ACTIVE` and `TCCCPR_TIME_BAND` did not.
The gap was exactly the shape of a human collections agent phoning a customer who had opted out
on 7 September, on 3 October.
**Fix:** a new `ctx.is_outreach` (anything that reaches the customer, `HUMAN_HANDOFF` included)
replaces `ctx.is_contact` in all eight rules that govern reaching a customer. `is_contact`
survives only where a rule is genuinely about message content.
**Why the tests missed it:** every invariant test drives the gate and asks it whether it was
right. If the gate's *scope* is wrong, a test built on the gate is wrong in the same direction.
`src/eval/verify.py` re-derives the properties from the recorded log using `ActionType`, and it
found the hole on its first run.
**What it cost:** 40 minutes, including the second gap below.
**What it changed about how I build:** I now have two checkers with different epistemics, and
that was not the plan — `verify.py` was written for the misspecification sweep's violation
column. It has already justified itself twice over. A checker that shares its premises with the
thing it checks is a consistency test, not a verification.

## 2026-08-30 — a message rescheduled into tomorrow was sent tonight

**Where:** `src/harness/runner.py`, same verifier run
**What happened:** contacts executing with a `scheduled_at` after an opt-out that logically
preceded them.
**Why:** the executor stamped `executed_at = scheduled_at` and acted immediately. So a MODIFY
that moved a message into a permitted window *tomorrow* was performed at tonight's tick — and if
the customer opted out later that same evening, the message had, in logical time, been sent after
the opt-out. The quiet-hours reschedule was real; the execution semantics were not.
**Fix:** the harness DEFERS. An action scheduled for a later day is not executed today; it is
re-decided on the day it lands, against the history as it stands then. Within a day an action may
be placed at any hour, because the tick is one decision instant for the whole day. Arm B's
Payment Link reminders moved from "tomorrow 11:00" to "today 11:00" as a consequence, which is
what Razorpay's documented cadence actually does.
**What it cost:** 20 minutes, and roughly 2% of Arm C's recovered rupees — a reschedule that used
to fire immediately now waits a day and sometimes loses the race to organic recovery.
**What it changed about how I build:** "schedule" and "execute" were the same verb in this
codebase and I had not noticed, because until Session 8 nothing checked the log for temporal
coherence. A MODIFY that reschedules is only honest if something actually waits.

## 2026-08-31 — `make report` was red and no test could have caught it

**Where:** `src/eval/report.py:33`, `LABEL`
**What happened:** `make report` died with `KeyError: <Arm.B_PRIME: 'B_PRIME'>`. Every other
target was green, `make prove` was 9/9, and the whole suite passed.
**Why:** Session 8 added Arm B′ to `src/eval/headline.py::ARMS`. `report.py` iterates that tuple
to build its per-arm table and looks each arm up in a `LABEL` dict it keeps privately. The dict
did not get the new arm. `headline.py` has its OWN `labels` dict, which did — so
`docs/RESULTS.md` regenerated fine and the failure lived only in the one target nothing tests.
**Fix:** `LABEL` gains B′, and a new `DISPLAY` tuple fixes reading order (B′ next to B, not last
where the run order puts it, because its contact budget is Arm C's realised one at the same
seed). `tests/unit/test_report_arms.py` asserts `set(DISPLAY) == set(ARMS)` in both directions,
so an arm added and not displayed now fails as loudly as one displayed and not run.
**Why the tests missed it:** the report takes ~4 minutes and builds off a 30-seed headline plus a
crossover sweep, so it is not in the suite, and I had been treating "the committed
`docs/report.html` opens" as evidence the target worked. It was evidence that it *had* worked, in
August, at the commit that produced it. A build artifact carries no signal about the code that
would rebuild it.
**What it cost:** 5 minutes to fix, one day of the target being silently broken.
**What it changed about how I build:** two label maps for one set of arms is the actual defect;
the KeyError is a symptom. The test I wrote asserts set-equality rather than merging the maps,
which is the cheaper half of the fix — merging them is still owed.

## 2026-08-31 — the repo could emit a Razorpay envelope and could not read one

**Where:** `src/sim/envelopes.py` → nothing
**What happened:** building `recovery try`, I went looking for the parser that turns a
`payment.failed` body into a `FailureEvent` and there wasn't one. `envelopes.py` builds
byte-shaped Razorpay envelopes; `src/sim/spec.py` constructs `FailureEvent` objects directly and
hands those to the harness. The emitter's output was never fed to anything.
**Why:** the simulator and the agent were built against the same *dataclass*, so the envelope was
only ever a claim about shape — carefully researched, correct as far as I can tell, and unexercised.
`src/audit/webhook.py` verifies the HMAC over the raw body and then the raw body goes nowhere.
**Fix:** `src/audit/ingest.py`, and `tests/unit/test_ingest.py` parses the emitter's own output
back for all seven modelled reasons. It lives under `src/audit/` and not `src/ui/` because
`src.audit` is inside the I9 firewall's forbidden-import set, so a parser that reached for ground
truth fails a test instead of passing review.
**What it cost:** 25 minutes, and it found one real thing: `method` is Razorpay's vocabulary, not
our rail. `upi` is UPI AutoPay when the payment recurs and a one-off collect when it does not.
A parser keyed on the string alone would have filed every UPI collect on the AutoPay rail and
given it AutoPay's debit windows.
**What it changed about how I build:** "we modelled the real payload shape" was, until today, a
claim with no consumer. I had read the docs properly and then never closed the loop, which is a
subtler failure than getting the shape wrong — nothing was false, and nothing was checked.

## 2026-08-31 — two rules I built cases for cannot fire on a tier-0 proposal

**Where:** `tests/fixtures/cases/`, building the case pack
**What happened:** I wrote a case meant to show `PREDEBIT_NOTICE_NOT_MATURE`, and it came back
ALLOW. Same for `TCCCPR_BLOCKED_PREFERENCE` with a FULLY_BLOCKED customer.
**Why:** both times the proposer is already correct. `propose()` will not emit a `RETRY_DEBIT`
until the cl.6(a) notice has matured — it emits the notice instead — so the gate never sees the
proposal that rule exists to deny. And FULLY_BLOCKED does not block service-under-inferred
consent (TRAI memorandum para 39), while tier 0 only ever proposes `SERVICE_INFERRED`; the deny
needs the *contract* to be discharged, which lapses inferred consent under DPDP s.7(a).
**Fix:** case 06 became the discharge case, which fires for the right reason. The notice case
stays where it belongs — `tests/fixtures/aggressive_retry.json`, a hand-written proposal, which
is exactly why `recovery explain` takes a proposal and not an event.
**What it cost:** 15 minutes, and the two rules are still only reachable by a proposal tier 0
would not make. That is a defensible design (defence in depth: the gate does not assume a correct
proposer) but it means the case pack cannot demonstrate them, and I would rather say that than
hand-write a proposal into a file called "a real webhook".
**What it changed about how I build:** I had assumed every encoded rule was demonstrable from an
event. Two are only demonstrable from an adversarial proposer, and the honest place to say so is
here rather than in a README bullet claiming coverage the pack does not have.

## 2026-08-31 — the AST clock test caught `fromtimestamp`, which I thought was safe

**Where:** `src/audit/ingest.py:90`
**What happened:** the new envelope parser turned Razorpay's epoch-seconds `created_at` into a
datetime with `datetime.fromtimestamp(int(raw), tz=IST)`. Every new test passed;
`tests/arch/test_no_wall_clock.py` failed the whole suite.
**Why:** the arch test bans `fromtimestamp` alongside `now`, `today` and `utcnow`, and it is
right to. My call passed an explicit `tz=`, so *that* call was deterministic — but the no-tz form
silently reads the host's local zone, and the test cannot tell the two apart without becoming a
test about keyword arguments.
**Fix:** epoch arithmetic instead — `datetime(1970,1,1,tzinfo=utc) + timedelta(seconds=ts)`, then
`.astimezone(IST)`. Needs no exemption.
**What it cost:** 5 minutes.
**What it changed about how I build:** my first instinct was to relax the test to allow the safe
spelling. That would have traded a blanket guarantee for a conditional one, in exchange for
saving one line — and the next person to write `fromtimestamp` would not have been passing a tz.
The rule is worth more than the line.

## 2026-08-31 — `make check-glyphs` prints a fix that cannot work, and I had believed it

**Where:** `src/ui/glyphs.py`, and its `SUGGESTED` line
**What I expected:** the gate is red because `noto-fonts-extra` and `ttf-indic-otf` are not
installed. Install them, gate goes green, record the Hinglish beats.
**What happened:** `fc-list :charset=0915` already returns **Noto Sans Devanagari** and about a
hundred other faces. The package is installed. `fc-list :charset=0915:spacing=100` returns
**nothing**, and would still return nothing after running the suggested command.
**Why:** there is no Devanagari *monospace* font to install. Devanagari forms conjuncts, so a
fixed advance width is not really a thing the script supports, and neither Noto nor the Indic
packages ship a `spacing=100` Devanagari face. The check is correct that the grid would break;
its remedy is fiction. I wrote `VERIFIED ON THIS MACHINE (2026-08-30)` in the docstring, and
what I verified was the *symptom*, never the *cure* — I never ran the command I told myself to run.
**Second thing found while checking the first:** I scanned the actual output of `make demo-frame`,
`make outreach`, `make outreach-adversarial`, `make demo-ladder` and `make cases` for codepoints in
U+0900–U+097F. **Zero hits.** No frame the demo records prints a single Devanagari character. The
only Devanagari in the repo is `RCV_FAIL_01_DEV` (marked SECONDARY, already self-described as
"gated behind check-glyphs") and `cold_open.json`'s `customer_name_deva`, which the cold-open
frame does not render. So the gate is wired into `make demo` and blocks the recording over a
script the recording never shows.
**Fix:** none yet, deliberately. Narrowing the probe to the codepoints the frames actually emit
is the right fix and it is a measurement rather than a guess, but it changes what `make demo`
will let me record, and that is a call to make with the video in front of me, not at the end of
a session. **Status: OPEN**, and now open for a documented reason instead of a wrong one.
**What it cost:** 20 minutes, and roughly a day of believing a `pacman` command would unblock
the recording.
**What it changed about how I build:** a check that prints a remedy owes the same evidence as a
check that prints a verdict. I tested the failure and shipped the fix untested, in a file whose
entire job is to fail before the recording rather than during it.

## 2026-08-31 — seven of the nine modules no test imports were the demo renderers

**Where:** the whole of `src/ui/`, found by running the suite in-process and diffing
`sys.modules` against `src/**/*.py`
**What I expected:** 407 test functions and 5,000 generated Hypothesis cases, so coverage
gaps would be in odd corners.
**What happened:** 46 of 55 modules load during a run. Of the nine that never load, **seven
render a frame in `docs/DEMO.md`** — `scoreboard` (the arm table), `prove` (the guarantee
table), `tail`, `outreach`, `ladder`, `frames` (the module that asserts the 80-column
geometry) and `glyphs`. Only `try` and `explain` were pinned.
**Why:** `CLAUDE.md`'s end-of-session rule 3 — *"confirm the CLI still prints the frames
DEMO.md specifies"* — is the one discipline item enforced by me looking at it, and it guards
the deliverable. Every session I looked, every session it was fine, and "I looked and it was
fine" leaves nothing behind. This is the same shape as the `make report` break: a thing that
works when observed, with no mechanism that would notice it stopping.
**Fix:** `src/ui/walkthrough.py` captures every frame from the real renderer and
`tests/unit/test_walkthrough.py` diffs the committed page against a fresh render. Untested
modules went 9 → 5. The first width check it ran found four defects, below.
**What it cost:** 15 minutes to measure, and it had been true since Session 0.
**What it changed about how I build:** I had been counting tests. The count was never the
problem — 68 of them are on one file of rule boundaries. What mattered was *which* modules
had none, and I had never once asked that question, because the number looked healthy.

## 2026-08-31 — the `explain` frame printed my home directory, and its text depended on my shell

**Where:** `src/ui/explain.py:219`, found by `test_every_authored_exhibit_fits_unwrapped`
**What I expected:** `$ recovery explain --proposal tests/fixtures/aggressive_retry.json`.
**What happened:** 101 columns of
`$ recovery explain --proposal /home/dev/Desktop/razopay_hackthon/tests/fixtures/aggressive_retry.json`.
**Why:** `explain()` echoes whatever `Path` it is handed. `make explain` passes a relative
path, so from the Makefile it looked right and had looked right for six sessions. Anything
that passes an absolute path — a test, a shell completion, the page generator — gets the
operator's home directory in the frame. `try_event` had solved this in Session 9 with a
private `_short()`, and `explain` never got it, even though `try_event` imports from `explain`.
**Second bug found while fixing the first:** `_short()` relativised against **`Path.cwd()`**.
That fixes the width and still leaves the frame's text a function of the shell that produced
it — `make explain` from the root, the same call from `pytest`, and the same call from the
generator would render three different lines. A frame like that cannot be pinned by a test at
all, which is presumably why it never was. `short_path()` now relativises against the repo
root, lives in `explain.py` as the single copy, and `try_event` imports it.
**Also fixed, same check:** three prose lines that ran past 80 columns and were being silently
soft-wrapped by rich — `outreach.py` (82), `duplicate_demo.py` (83), `ladder.py` (100). All
three reflowed without changing a word.
**What it cost:** 30 minutes for all four.
**What it changed about how I build:** the width test only works because it renders at 200 and
asserts 80. `test_try_frame.py` had that reasoning written in its docstring since Session 9 and
I applied it to exactly one command. A technique that is right for one frame is right for all
of them, and copying the assertion is cheaper than copying the lesson later.

## 2026-08-31 — the whole LLM layer was uncovered, and two mechanisms said otherwise

**Where:** `src/llm/`, `config/pricing.yaml:1`, `Makefile:refresh-cache`
**What I expected:** rules 12 and 13 are HARD RULES in CLAUDE.md — model pinned, cache key
composition, replay fatal on a miss, refusal checked before `.content`, `usage` recorded — so
something must be checking at least some of them.
**What happened:** nothing was. `pytest tests/unit -k llm --collect-only` returned **zero
tests**. The only test file that so much as names `src.llm` is the firewall test, which checks
what it does *not* import.
**Why it looked covered, which is the actual finding:**
  * `config/pricing.yaml` line 1 read *"Cost accounting is ASSERTED, not estimated.
    `tests/unit/test_cost_accounting.py` checks the arithmetic against recorded
    `response.usage`, never against a guess."* **That file never existed.** The comment was the
    only reference to that filename anywhere in the repo. I wrote it in Session 0 as a promise
    to myself and then read it back for eight sessions as if it were evidence.
  * `make refresh-cache` runs `RECOVERY_LLM=record pytest tests/unit -q -k llm`. With no test
    matching `llm`, the target exits 0 having recorded nothing. The one command whose entire
    job is populating the cache could never populate it, and its success was indistinguishable
    from its failure.
  * `tests/unit/test_results_doc.py` already had `test_every_invariant_links_to_a_file_that_exists`.
    It scans README.md only. The one broken citation in the repo was in `config/`.
**Real bug found by writing the tests:** `complete_structured` computed its lookup key from the
`prompt_version` **argument**, while `_call_api` built the stored key and the record's
`prompt_version` from the **module default**. Recording under any non-default version wrote an
entry under a key replay would never ask for — and replay is fatal on a miss, so the next run
dies with `CacheMiss` and the cache looks corrupt rather than mis-keyed. Latent today because
`draft.py:139` does not pass the argument, so nothing had ever exercised it.
**My own test was wrong first, and this is the part worth keeping:** the regression test I wrote
monkeypatched `_call_api` and asserted the round trip. It **passed against the broken code**,
because the bug lives inside the function the stub replaced. I only caught it because I
reintroduced the defect to check the test failed. It now stubs the anthropic SDK instead, so the
real key computation runs, and it is verified red on the defect and green on the fix.
**Fix:** `tests/unit/test_llm_contract.py`, 27 tests, no API key needed — the SDK is stubbed, so
`_call_api` is exercised without a network call. `prompt_version` threaded through `_call_api`.
`pricing.yaml` cites the file that exists. The doc-citation check widened to `config/` and
`docs/` so a comment cannot claim a test again.
**What it cost:** 50 minutes.
**What it changed about how I build:** two things. A citation is a claim and gets checked like
one — the comment in `pricing.yaml` was load-bearing for my own confidence and cost nothing to
verify. And a regression test that has never been observed to fail is not a regression test; it
is a test-shaped object. Reintroducing the defect took ninety seconds and was the only reason I
learned mine was hollow.
**Still not covered, said plainly:** no test here makes a real API call, so `fixtures/llm_cache/`
is still empty and the recorded-cache path has never run against Anthropic. `make refresh-cache`
now selects 27 tests but none of them records. The cost accounting is checked as arithmetic over
a `usage` dict, never against a bill.

## 2026-08-31 — the price-of-the-gate chart printed three labels on top of each other

**Where:** `src/eval/charts.py::price_of_the_gate`, visible in `docs/report.html`
**What I expected:** five labelled points, four on zero breaches and Arm D up and to the right.
**What happened:** the four zero-breach labels collided into

```
B' volume-CBGRotchodpAryC default
```

the x-axis printed eight ticks of `1,800,000` overlapping each other, and the phrase *"The price
of the gate"* appeared twice about six millimetres apart — once as the section `<h2>` from
`report.py` and once as the axes title.
**Why:** three separate causes with one root. Arm B and Arm C recover within about ₹36,000 of
each other on an axis 1.6 million wide — under 3% of the width — so labels centred on the
markers cannot not collide. Eight nine-character tick labels do not fit across nine inches at
16pt, and **matplotlib overlaps them silently rather than dropping any**, so nothing failed. And
the chart's own house style says *"the message is in the title"*, which is right for a chart that
stands alone and wrong for one embedded under a heading that already says it.
The root is that this was a base64 PNG inside a generated HTML file and the only check it ever
had was me looking at it. Every other generated artifact in this repo grew a test the moment it
broke; the charts never broke visibly enough to earn one.
**Fix:** short arm ids at the markers instead of full names, spread sideways within a crowded
group — sideways rather than staggered downwards, because the crowded points sit ON zero and a
downward nudge put `B` under the x-axis on top of a tick, which I only saw because I rendered it
and looked. Ticks in lakhs with at most six of them. No axes title. `price_figure` split out from
`price_of_the_gate` so `tests/unit/test_charts.py` can render the figure and compare the actual
pixel bounding boxes of the drawn text.
**Found by the new test, not by me:** `set_ylim` went singular when every arm has zero breaches —
which is the outcome this entire repo argues for. The ideal case was the one that warned.
**What it cost:** 35 minutes, plus two four-minute report rebuilds.
**What it changed about how I build:** "the labels do not overlap" is a measurable claim and I had
been re-checking it by eye on every rebuild, which is the same thing as not checking it. The test
compares rendered extents, so it fails when someone adds a sixth arm — which is the case I would
never have thought to look at.

---

## 2026-09-01 — a policy rule had been binding 205 times a run with no test behind it

**Where:** `config/policy.yaml` PROMISE_ACTIVE (sev 65), `tests/unit/test_rule_boundaries.py`
**What I expected:** CLAUDE.md says every policy rule needs a fires / does-not-fire pair one unit
either side of its boundary. Seventeen rules, seventeen boundary pairs. I had never checked that
claim with anything except my own memory of having written them.
**What happened:** the new ablation test walks `tests/` by AST looking for a call to each rule's
predicate function and found sixteen. `promise_active` had none. No test anywhere called it.
**Why:** PROMISE_ACTIVE is the only rule whose input comes from module 8B (reply understanding)
rather than from the event envelope or the customer record, so it needed a `PromiseToPay` in the
history and there was no factory for one. Every other rule could be tested with the factories
that already existed, so every other rule got tested. The rule itself works — it fires 205 times
across three seeds and removing it changes 80 executed actions — which is exactly why nothing
ever drew attention to it. A rule that is silently correct looks identical to a rule that is
tested.
**Fix:** a `promise()` factory in `tests/factories.py` and four cases: the grace-day boundary at
0.99 / 1.0 / 1.01 days, the silent-retry carve-out, the `HUMAN_HANDOFF` case, and the undated
"I'll pay soon" reply that must suppress nothing. Then
`test_ablation.py::test_every_rule_has_a_direct_predicate_test` so the count can never silently
drop to sixteen again.
**What it cost:** 20 minutes, and it was free — it fell out of building the ablation table for a
different reason.
**What it changed about how I build:** I had been treating "every rule has a boundary pair" as a
rule I follow rather than a property I check, and those are not the same kind of thing. The AST
scan is nine lines. A grep would not have worked here for a reason worth writing down: `grep
promise_active` matches the import line, the predicate definition and two comments, so it would
have reported the rule as covered while it had no test at all.

