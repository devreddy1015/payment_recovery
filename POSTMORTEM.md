# POSTMORTEM

**Incident:** a human collections agent could phone a customer who had revoked consent.
**Date:** 30 August 2026, Session 8.
**Severity:** the highest in this repo. It is a breach of I2, the one invariant with no
expiry and no exception, and **every invariant test was green while it was live.**

This is the incident written out in full. `BREAKAGE.md` is the unpolished running log of
everything else; a second, earlier incident is summarised at the end of this file.

---

## 1. What went wrong

I2 CONSENT_IS_ABSORBING says: after an opt-out at T, **zero** outbound contacts for that
customer at any time after T, on any channel, for any event type, for the rest of the run. No
expiry, no cooling-off, no exception.

Arm C executed a `HUMAN_HANDOFF` for `cust_1309` on 3 October. That customer had opted out on
7 September, 26 days earlier. The gate allowed it. `make prove` was 9/9 green at the time,
including I2 with 500 generated Hypothesis cases.

## 2. How it was reproduced

It was not reproduced from a report. It was found by a tool built for a different job.

Session 8 needed an invariant-violation column for the misspecification sweep, and the column
would have been worthless if computed by the policy engine — a checker that consults the same
predicates reports zero under every attack and proves nothing. So `src/eval/verify.py`
re-derives the properties **from the audit log**, using the recorded `ActionType`, `channel` and
timestamps rather than any policy code.

Its first run on a clean Arm C printed:

```
C: violations=101  (i2=1  i5cap=100  i3r=0)
```

101 violations in a run that nine green invariants said was clean. Deterministic, at seed 7,
every time.

## 3. Evidence collected

- The verifier names the record. `I2 rec_23705 cust_1309`.
- Dumping every record for that customer showed the arc plainly: an opt-out at
  `rec_01811` on 09-07 20:40, then `CONSENT_REVOKED_90D` correctly denying a `SEND_MESSAGE`
  on 09-08, 09-09, 09-10 — and then, on 10-03, a `HUMAN_HANDOFF` with an **ALLOW** verdict and
  no rule fired at all.
- The 100 `i5cap` violations were the same shape: handoffs, not counted against the contact cap.
- So the rule was not mis-evaluating. It was **not being asked**.

## 4. Root cause

`CONTACT_ACTIONS` is `{SEND_PRE_DEBIT_NOTICE, SEND_MESSAGE, SEND_PAYMENT_LINK,
SEND_REAUTH_LINK}`. `HUMAN_HANDOFF` is deliberately not in it, and that is defensible on its own
terms: a handoff is not a message.

But `HUMAN_HANDOFF` **is** rung 4 on the intrusiveness ladder. So `LADDER_MONOTONE` governed it —
via a separate `LADDER_ACTIONS` set that *did* include it — while `CONSENT_REVOKED_90D`,
`OUTREACH_BUDGET`, `COOLDOWN_ACTIVE`, `TCCCPR_TIME_BAND`, `TCCCPR_BLOCKED_PREFERENCE`,
`TCCCPR_TRANSACTIONAL_WINDOW`, `PROMISE_ACTIVE` and `RECOVERY_AGENT_HOURS` all gated on
`ctx.is_contact` and did not.

**Two sets described "reaching the customer" and they disagreed.** The gap between them was
exactly the shape of a human collections agent, which is the single most intrusive thing this
system can do.

**Why every test missed it.** Every file in `tests/invariants/` drives the gate and asks the gate
whether it was right. If the gate's *scope* is wrong — not its logic, its scope — a test built on
the gate is wrong in the same direction. The Hypothesis strategy that generates contact proposals
draws from `_CONTACT_TYPES`, which is the same list. The property test and the production bug
shared a premise, so 500 generated cases could not find it and would not have found it at 500,000.

## 5. The fix

One predicate, used everywhere a rule governs reaching a customer:

```python
@property
def is_outreach(self) -> bool:
    """Anything that reaches the customer, INCLUDING `HUMAN_HANDOFF`."""
    return self.proposal.action_type in LADDER_ACTIONS
```

`ctx.is_contact` survives only where a rule is genuinely about message *content* — the
promotional-contamination check has nothing to inspect on a handoff. Eight rules moved to
`is_outreach`, and `src/audit/projection.py` now records a handoff as a contact so the budget can
see it.

The fix is deliberately at the level of the *class* of error, not the instance. Adding
`HUMAN_HANDOFF` to `CONTACT_ACTIONS` would have closed this hole and left the two-sets problem
in place for the next action type.

## 6. How the fix was verified

Not by re-running the tests that had passed while the bug was live.

1. `src/eval/verify.py` on Arm C: **0 violations**, across every category, at the seed that
   produced the breach.
2. `test_the_verifier_can_actually_fail` runs the same verifier against Arm D — the ungated arm —
   and asserts it lights up. A checker only ever observed to pass is indistinguishable from one
   that always passes.
3. `test_the_verifier_catches_a_contact_after_an_opt_out_specifically` hand-builds a three-record
   log containing exactly this violation and asserts it is caught, so the detection cannot
   regress silently.
4. The misspecification sweep now reports that column across four scenarios in which the world is
   deliberately wrong. It reads zero four times.

## 7. What changed to prevent recurrence

- **There are now two checkers with different epistemics, and that was not the plan.**
  `verify.py` was written for a table in a report. It has since found two production bugs. A
  checker that shares its premises with the thing it checks is a consistency test, not a
  verification, and I did not have a verification until Session 8.
- **A standing rule: when two sets describe the same concept, one of them is wrong.**
  `CONTACT_ACTIONS` and `LADDER_ACTIONS` both meant "reaching the customer" and differed by one
  member. That difference was invisible in review and obvious from the log.
- **Property tests must not draw from the same enumeration the production code branches on.**
  The strategy and the predicate shared `_CONTACT_TYPES`, which is why 500 cases found nothing.
- The second bug the same verifier run found — an action rescheduled into tomorrow being executed
  tonight, so a message could be sent *after* an opt-out in logical time — is in `BREAKAGE.md`
  under the same date. It cost about 2% of Arm C's recovered rupees to fix, because a reschedule
  that used to fire immediately now actually waits.

---

## Submission form: "what broke and how you got out"

*Draft, ~200 words. Lifted from the above; the incident is chosen because I did not anticipate
it and because the fix generalised.*

> My agent phoned a customer who had revoked consent. It was a breach of the one invariant I had
> said has no exceptions, it ran for a whole 45-day simulated horizon, and all nine of my
> invariant tests were green while it happened.
>
> I found it because I had built a second checker for an unrelated reason. My misspecification
> sweep needed a violation column, and a column computed by the policy engine would have read
> zero under every attack and proved nothing — so I wrote one that re-derives the invariants from
> the audit log instead. On its first run it reported 101 violations in a run nine green tests
> called clean.
>
> The cause was that two sets in my code both meant "reaching the customer" and differed by one
> member: `HUMAN_HANDOFF` was on the escalation ladder but not in `CONTACT_ACTIONS`, so the
> ladder governed it and the consent rule never saw it. My property tests missed it because the
> Hypothesis strategy drew from the same list the production code branched on — the test and the
> bug shared a premise.
>
> I fixed the class, not the instance: one `is_outreach` predicate, used by all eight rules that
> govern reaching a customer. What I actually learned is that until that session I had a
> consistency test, not a verification.

---

## Second incident: the crash-resume path diverged from a log it had itself produced

Session 3, and it would also have shipped. Summarised in full below.

### What went wrong

`audit.jsonl` is the only state in this system. On restart, the run re-executes from day 0 into
a sink opened in resume mode; the sink verifies each replayed record against what is already on
disk and skips it, then starts appending where the log ends.

The first crash-resume test to run at a mid-file kill index failed:

```
ResumeMismatch: replay diverged at seq 71:
  log has      PROPOSAL       rec_00071 (evt_10050),
  replay produced EVENT_OBSERVED rec_00071 (evt_10020)
```

The same code, the same seed, the same world — and by record 71 the resumed run was making
different decisions about different customers.

### How it was reproduced

Deterministically, first try, and that mattered. `config/chaos.yaml` enumerates the kill
indices `[1, 7, 23, 91, 400]` and commits them; the test is parametrised over that list, not
over a random kill point. Indices 1, 7 and 23 passed. 91 and 400 failed.

That pattern was the first real clue: the failure needed the crash to land *late enough that the
pre-crash log contained records from days the re-run had not reached yet*.

A repo whose headline claim is determinism cannot kill itself at a random point and then assert
same-seed equality. Had the kill point been random, this would have been a flaky test that
passed on re-run about half the time, and it would have been triaged as flake.

### Evidence collected

- The `ResumeMismatch` message names both records, so the divergence had a *shape*: the log was
  ahead of the replay in the event stream, not merely different.
- Kill indices 1, 7 and 23 pass; 91 and 400 fail. The reduced world opens ~2 cases per day, so
  record 71 is around day 6 — the first point at which a customer had accumulated contacts on
  more than one day.
- The diverging record is an `EVENT_OBSERVED`, which the runner emits unconditionally at the
  start of a day. It cannot depend on any decision. So the *ordering* had shifted, which meant an
  earlier decision had produced a different number of records.

### Root cause

`JsonlSink.__init__(resume=True)` read the whole log and indexed **all** of it into
`_by_customer` immediately, so that `for_customer()` would be fast.

`project_history(log, customer_id, now)` folds exactly that list. So on day 2 of the re-run, the
fold returned contacts the customer would not receive until day 9. `EventHistory.contacts_within`,
`last_contact_at` and `highest_rung` all came back with the future in them. `COOLDOWN_ACTIVE`
denied a contact that had not happened yet; `OUTREACH_BUDGET` counted spend not yet incurred; the
decider proposed differently; the record stream diverged.

**The determinism was never broken. The *visibility* was.** I had been thinking of the log as a
store — something you query. It is a tape — something that has a position. Handing a reader the
whole tape is the same class of error as leaking test labels into training, and it looks like an
optimisation right up until it doesn't.

### The fix

The replay records are no longer indexed at open. `append()` indexes each one **as it is
consumed**, so the sink's visible state advances in lockstep with the replay cursor, and
`records()` returns only the consumed prefix:

```python
def records(self) -> Sequence[AuditRecord]:
    """The replay PREFIX that has actually been re-derived, plus what was written
    after it. Never the whole file: a record the re-run has not reached yet is
    not part of the state the re-run may see."""
    return [*self._replay[:self._consumed], *self._records]
```

Nothing in the executor changed, and that is the part worth noticing. Because there is exactly
one source of state, "resume" is not a mode the executor has to know about: it re-executes
normally and the sink does the deduplication. A design with a parallel key store would have
needed a resume path in the executor too, and that path would have been the second place this
bug could live.

### How the fix was verified

Not by "it no longer raises". Three things:

1. `test_crash_resume_matches_uninterrupted_run`, parametrised over all five enumerated kill
   indices, asserts the **canonical projection** — sorted idempotency keys, per-customer contact
   counts, recovered paise — is identical to the uninterrupted run. Never byte-equality of the
   log: a resumed log legitimately differs, and `wall_ts` is excluded from every hash.
2. `test_torn_trailing_line_resume` truncates the log to a byte offset **inside** the final
   record, not at a record boundary. A crash test that only ever crashes at boundaries proves
   nothing about crash safety.
3. `test_a_divergent_replay_is_an_error_not_a_silent_overwrite` resumes a log written by one arm
   into a run of a different arm and asserts it **raises**. The resume path is only worth
   anything if it can still fail; a check that has only ever been observed to pass is
   indistinguishable from a check that always passes.

### What changed to prevent recurrence

- **The sink verifies, it does not trust.** Every replayed record is compared by content hash
  before being skipped. The first divergence is an error naming both records, which is how this
  incident was diagnosed in one reading rather than by bisection.
- **A second bug of the same shape was found and fixed the same day.** The reduced world used by
  the crash tests produced 188 records, and one enumerated kill index is 400 — so that case had
  been silently testing nothing. The fixture now asserts the largest kill index lands inside the
  run. "The system survived" and "the system was never attacked" produce the same green tick.
- **A standing rule:** any component that reads the log has a *position*, and the default answer
  to "should this reader see the whole file?" is no.
