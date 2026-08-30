# POSTMORTEM

**Incident:** the crash-resume path diverged from a log it had itself produced, at the same
seed, deterministically.
**Date:** 30 August 2026, Session 3.
**Severity:** would have shipped. The system recovered from a crash, finished cleanly, and
produced a *different* set of customer contacts than the uninterrupted run — with no error, no
warning, and a log that looked correct in isolation.

This is one incident from `BREAKAGE.md`, written out in full. The rest of that file is
deliberately unpolished; this one is the worked example.

---

## 1. What went wrong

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

## 2. How it was reproduced

Deterministically, first try, and that mattered. `config/chaos.yaml` enumerates the kill
indices `[1, 7, 23, 91, 400]` and commits them; the test is parametrised over that list, not
over a random kill point. Indices 1, 7 and 23 passed. 91 and 400 failed.

That pattern was the first real clue: the failure needed the crash to land *late enough that the
pre-crash log contained records from days the re-run had not reached yet*.

A repo whose headline claim is determinism cannot kill itself at a random point and then assert
same-seed equality. Had the kill point been random, this would have been a flaky test that
passed on re-run about half the time, and it would have been triaged as flake.

## 3. Evidence collected

- The `ResumeMismatch` message names both records, so the divergence had a *shape*: the log was
  ahead of the replay in the event stream, not merely different.
- Kill indices 1, 7 and 23 pass; 91 and 400 fail. The reduced world opens ~2 cases per day, so
  record 71 is around day 6 — the first point at which a customer had accumulated contacts on
  more than one day.
- The diverging record is an `EVENT_OBSERVED`, which the runner emits unconditionally at the
  start of a day. It cannot depend on any decision. So the *ordering* had shifted, which meant an
  earlier decision had produced a different number of records.

## 4. Root cause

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

## 5. The fix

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

## 6. How the fix was verified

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

## 7. What changed to prevent recurrence

- **The sink verifies, it does not trust.** Every replayed record is compared by content hash
  before being skipped. The first divergence is an error naming both records, which is how this
  incident was diagnosed in one reading rather than by bisection.
- **A second bug of the same shape was found and fixed the same day.** The reduced world used by
  the crash tests produced 188 records, and one enumerated kill index is 400 — so that case had
  been silently testing nothing. The fixture now asserts the largest kill index lands inside the
  run. "The system survived" and "the system was never attacked" produce the same green tick.
- **A standing rule:** any component that reads the log has a *position*, and the default answer
  to "should this reader see the whole file?" is no.
