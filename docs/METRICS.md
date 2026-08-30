# METRICS.md

**Pre-registered in Session 1, before any arm had been run against a policy gate.**
Written down first so that no definition in here can be chosen after seeing which one
flatters the result. Where a number turned out worse than expected, the definition stays.

---

## The batch

400 customers x a 45-day horizon, yielding **~1,200 revenue-at-risk events per run**;
**30 seeds**; the rail mix pinned in `config/simulator.yaml` before any code existed.
`N` events is printed in the table, always.

Ground truth is a function of the **seed alone** — the true failure cause, the day the
customer would have self-healed with nobody touching them, their response propensity and
their literal reply text. Every arm therefore faces the *same* customer with the *same*
problem on the *same* day. That is what makes the per-seed deltas a **paired** comparison
rather than four independent samples, and it is why the confidence interval goes on the
difference and not on three separate arms.

Action *outcomes* are drawn separately, from an RNG seeded on the action's own
idempotency key, so an action taken only in Arm C cannot consume a draw that Arm A would
otherwise have seen.

## Primary and secondary

- **`recovered_paise`** *(PRIMARY)* — sum of `amount_paise` over events whose
  subscription or invoice reaches a paid terminal state inside the horizon.
- **`recovered_count`** *(SECONDARY)*.

Money is integer paise everywhere. Never a float, never a `Decimal`, never rupees.

## Lift

- **incremental lift** — per seed `s`, `Δ_s = (C_s − B_s) / B_s`. Reported as a **paired
  bootstrap 95% CI over the 30 Δ values** plus an **exact sign test**. Never three
  independent CIs on shared seeded populations. Bootstrap rather than a normal
  approximation, because recovered rupees is heavy-tailed.
- **per-rail lift** — the same estimator computed *within* each of `upi_autopay`,
  `card_subscription`, `emandate`, `payment_link`. Pooling them would average over four
  different incumbents; see the Arm B note below.
- **volume-matched lift** — `(C − B′)` with the same estimator. Separates decision
  quality from contact volume.

## Cost and contact

- **contacts per recovery** — executed contacts ÷ `recovered_count`, per arm.
- **cost per recovered rupee** — (input + output tokens × `config/pricing.yaml` rates ×
  the pinned USD/INR rate) ÷ `recovered_paise`. Computed from `response.usage`, **never
  estimated**. Accumulated from day one so the question is answerable now, rather than
  discovered at hour 45 to be unrepresentable.
- **channel spend** — the rolling-30-day paise budget, tracked separately from LLM tokens
  so the compliance cap is not entangled with model pricing.

## The counter that only Arm D moves

- **`policy_breaches`** — the count of executions for which one or more encoded
  predicates *would have* returned DENY, broken out by rule. Non-zero only for Arm D.
  This is **a count of my predicates on a synthetic population**. It is never described
  as a legal finding, and Arm D is never said to "break the law N times": it
  **breaches encoded policy rules** N times.
- **invariant violations** — must read 0 for arms A, B′ and C in every cell of every
  table, including the misspecification sweep.

  **Arm B is scoped OUT of this counter, deliberately.** Razorpay's lifecycle
  notifications fire on the platform's clock, not ours. Counting them as *our* breaches
  would be dishonest in one direction, and calling Razorpay's shipped product
  non-compliant would be dishonest in the other. This is said in the README too.

## Diagnostics

- **crossover** — the organic-recovery rate at which the paired CI for `C − B` first
  includes zero, computed at fixed seeds across sweep points, reported with its own CI
  and a named list of the calibration parameters it is most sensitive to.
- **Tier-0 coverage** — share of events classified without escalation, reported against
  the **ambiguous share pre-registered at 0.18 in `config/simulator.yaml` and committed
  before the classifier was written**. That pre-registration is what makes it a
  measurement rather than a dial. The ceiling is therefore ~82% by construction and the
  table shows the gap rather than closing it with a guess.
- **exception list** — every event routed to `HUMAN_HANDOFF`, uncensored, with the total
  rupee value sitting in the bucket.
- **contacts suppressed by `ISSUER_DOWN`**, **conversions attributable to
  `RAZORPAY_RECURRING_LIMIT_15K`**, **promise-kept rate**, **promise-to-cash lag (days)**,
  **broken-promise recovery rate**.

---

## Things that will look like bugs and are not

**Arm A's observed recovery rate is ~0.15, not the 0.22 in `calibration.yaml`.**
`organic_recovery.base_rate_30d` is defined over a 30-day window measured from the
failure. An event that fails on day 40 of a 45-day horizon cannot show its 30-day organic
recovery inside the run. The observed rate is therefore *right-censored* by the horizon
and will always sit below the parameter. Reporting the parameter as though it were the
observed rate would be the flattering error; reporting the censored figure is the honest
one. The sweep in Session 8 moves the parameter, not the observed rate.

**Arm B is strong.** On this world Arm B recovers roughly three times what Arm A does. It
is supposed to. An incumbent that loses badly is an incumbent that has been broken rather
than beaten, and `tests/unit/test_arm_b_behaviour.py::test_arm_b_recovers_substantially_more_than_arm_a`
fails the build if that ever stops being true.

**The eMandate retry count and the Payment Link reminder cadence are business defaults,
not documented behaviour.** Razorpay documents the eMandate holiday shift, the
gate-on-previous-outcome rule, the reminder cap of 3 and the two reminder windows. It does
not publish an eMandate retry count or the spacing between reminders. Those two numbers
live under `platform_behaviour_business_defaults` in `calibration.yaml`, with sources that
say `BUSINESS DEFAULT, NOT DOCUMENTED` in those words. There is also **no NPCI cap on
re-presenting a failed NACH debit** — NPCI/2023-24/NACH/001 caps mandate *registration*
resubmission only.

---

## The finding, recorded before it could be tuned away (Session 4)

**Pooled, Arm C is roughly level with Arm B. Per rail, it is not close.**

```
  C vs B, per rail                      lift        contacts
    upi_autopay                       +32.2%          0.76x
    payment_link                      +20.1%          0.23x
    emandate                          +17.3%          0.43x
    card_subscription                 -45.4%          0.29x
```

Three rails win decisively on a fraction of the contacts. The card rail loses badly, and the
reason is structural rather than a bug:

**Every compliant retry needs its own 24-hour cl.6(a) pre-transaction notice. Razorpay's
documented card ladder retries at T+0/T+1/T+2/T+3.** A notice that must mature for 24 hours,
plus a 3-day cooldown between contacts, gives Arm C an effective retry cadence of about four
days on a rail where the incumbent retries three times in three. `P(recover)` decays as the
failure ages, so the incumbent collects first.

Two things this repo will **not** do about it:

1. **It will not claim Razorpay is non-compliant.** We encode Razorpay's *documented retry
   behaviour* in Arm B. Whether that ladder satisfies cl.6(a) is a question about an issuer's
   notification practice that we cannot see and have no standing to answer. This is the same
   reason Arm B is scoped out of the breach counter.
2. **It will not loosen a rule until the number turns.** One loosening was made in Session 4 and
   it is the only one: `OUTREACH_BUDGET.exempt_from_count` stops a mandatory cl.6(a) notice from
   consuming a *discretionary* contact slot, because the cap it is calibrated to — Razorpay's
   maximum of 3 — is a cap on **reminders**. Counting a mandatory notification against it made
   the rule stricter than the thing it claimed to be calibrated to. The notice still counts
   against the rolling **spend** cap, and
   `test_a_mandatory_notice_is_exempt_from_the_COUNT_cap_but_not_from_the_SPEND_cap` is what
   stops that exemption becoming a hole. It moved the card rail from -47.4% to -45.4%. It did
   not rescue the number and it was not expected to.

`tests/unit/test_arm_c_and_d.py::test_arm_c_beats_the_incumbent_on_three_rails_and_loses_on_cards`
pins this so it cannot drift silently in either direction. If Arm C ever starts *winning* the
card rail, either the 24-hour notice stopped being enforced or Arm B stopped retrying — and the
test says to check before celebrating.

**This is what shipping a counterfactual is for.** An agent measured only against itself would
have reported "recovered ₹13 lakh" and stopped. The pooled number here is roughly a draw, the
per-rail split is decisive in both directions, and the honest headline is the per-rail one.

## Why `contacts suppressed by ISSUER_DOWN` is a small number

About 10 per run, not hundreds. The harness takes **one decision instant per logical day**
(`docs/DECISIONS.md` D3), so the rule can only suppress an outage that is still open at 20:40
IST. Most outages open and close between ticks, and the agent's later retries then succeed at
the post-resolution rate. A system deciding on webhook arrival would suppress far more. The
number is reported as measured; the tick cadence that limits it is a stated design constraint,
not a caveat invented after seeing the result.
