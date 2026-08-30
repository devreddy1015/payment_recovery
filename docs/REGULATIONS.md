# REGULATIONS.md

**Generated from `config/policy.yaml` by `src/ui/regdoc.py`. Do not edit by hand.**
`tests/unit/test_regulations_doc.py::test_the_generated_doc_matches_policy_yaml`
regenerates this file and diffs it, so a citation that drifts from the rule that
enforces it is a build failure rather than an embarrassment.

Three bases, and the distinction between them is the whole credibility argument:

| basis | means | must carry | must NOT carry |
|---|---|---|---|
| `REGULATORY` | encodes a real instrument | citation, effective_date, binds | a rationale |
| `PLATFORM` | encodes documented vendor behaviour | a razorpay.com/docs or NPCI URL, confidence | — |
| `BUSINESS` | our own default | a free-text rationale | **any citation** |

A `BUSINESS` rule dressed up with a citation would be our preference wearing the
clothes of law. The schema forbids it and `src/core/config.py` raises on it.


## The rules, by severity

| rule_id | sev | basis | document | clause | effective_date | binds | conf | enabled |
|---|---|---|---|---|---|---|---|---|
| `CONSENT_REVOKED_90D` | 100 | REGULATORY | TCCCPR 2018 (2nd Amdt) 2025, Schedule entry (g); DPDP Act 2023 s.6(4), s.7(a) | - | 2025-02-01 | sender | - | on |
| `PREDEBIT_NOTICE_NOT_MATURE` | 88 | REGULATORY | RBI/DPSS/2026-27/396 | cl.6(a) (E-mandate Framework, 2026) | 2026-04-21 | issuer | - | on |
| `TCCCPR_BLOCKED_PREFERENCE` | 86 | REGULATORY | TCCCPR 2018 | cl.(z) as substituted 2025; Schedule-II Note-3; EM para 39 | 2025-02-01 | sender | - | on |
| `TCCCPR_PROMO_CONTAMINATION` | 84 | REGULATORY | TCCCPR 2018 | cl.(au), second proviso | 2018-07-19 | sender | - | on |
| `MANDATE_INELIGIBLE` | 82 | PLATFORM | https://razorpay.com/docs/payments/subscriptions/upi/subsequent-payments/ | - | - | none | PRIMARY | on |
| `CARD_RETRY_UNAVAILABLE` | 80 | PLATFORM | https://razorpay.com/docs/payments/subscriptions/cards/manual-charge/ | - | - | none | PRIMARY | on |
| `RAZORPAY_RECURRING_LIMIT_15K` | 78 | PLATFORM | https://razorpay.com/docs/payments/subscriptions/settings/ | - | - | none | PRIMARY | on |
| `DISPUTE_HOLD` | 76 | BUSINESS | - | - | - | none | - | on |
| `ISSUER_DOWN` | 70 | PLATFORM | https://razorpay.com/docs/webhooks/payloads/payments/#payment-downtime | - | - | none | PRIMARY | on |
| `PROMISE_ACTIVE` | 65 | BUSINESS | - | - | - | none | - | **off** |
| `TCCCPR_TRANSACTIONAL_WINDOW` | 60 | REGULATORY | TCCCPR 2018 | cl.(bt) | 2018-07-19 | sender | - | on |
| `LADDER_MONOTONE` | 55 | BUSINESS | - | - | - | none | - | on |
| `OUTREACH_BUDGET` | 50 | BUSINESS | - | - | - | none | - | on |
| `COOLDOWN_ACTIVE` | 45 | BUSINESS | - | - | - | none | - | on |
| `TCCCPR_TIME_BAND` | 30 | REGULATORY | TCCCPR 2018, Schedule-II, item 3, Note-1 | - | 2018-07-19 | sender | - | on |
| `UPI_AUTOPAY_EXECUTION_WINDOW` | 25 | PLATFORM | NPCI UPI circular OC-215 / 215-A, 21 May 2025 (enforced 1 Aug 2025), as reported | - | - | none | REPORTED | on |
| `RECOVERY_AGENT_HOURS` | 20 | REGULATORY | RBI (Responsible Business Conduct) Directions, 2025, 28 Nov 2025; prior instructions repealed via DOR.RRC.REC.302/33-01-010/2025-26; as amended by circulars notified 6 Aug 2026, in force 1 Jan 2027 | - | 2025-11-28 | lender | - | **off** |

## What each rule actually says

### `CONSENT_REVOKED_90D` — severity 100, REGULATORY

**Citation:** TCCCPR 2018 (2nd Amdt) 2025, Schedule entry (g); DPDP Act 2023 s.6(4), s.7(a)

**Effective:** 2025-02-01 · **Binds:** sender

Verbatim: "the Sender shall be allowed to re-acquire consent of such customer only after ninety (90) days from the date of revoking consent or opting-out." Opt-out is ABSOLUTE and ABSORBING -- no expiry, no cooling-off. DPDP s.7(a) is the lawful basis for dunning and it self-terminates the moment she objects.

### `PREDEBIT_NOTICE_NOT_MATURE` — severity 88, REGULATORY

**Citation:** RBI/DPSS/2026-27/396 cl.6(a) (E-mandate Framework, 2026)

**Effective:** 2026-04-21 · **Binds:** issuer

Verbatim cl.6(a): "An issuer shall send a pre-transaction notification to the customer, at least 24 hours prior to the actual charge / debit." binds=ISSUER. It reaches a merchant via cl.10(c): "An acquirer shall ensure compliance with these directions by merchants on-boarded by them." NEVER describe a merchant debit as "illegal" under 6(a). Applicability is limited by cl.2 to cards / PPI / UPI -- NOT NACH or eNACH.

### `TCCCPR_BLOCKED_PREFERENCE` — severity 86, REGULATORY

**Citation:** TCCCPR 2018 cl.(z) as substituted 2025; Schedule-II Note-3; EM para 39

**Effective:** 2025-02-01 · **Binds:** sender

NOT a blanket DND deny. Post-Feb-2025 FULLY BLOCKED blocks only "service types of Commercial Communications requiring Explicit Consent as well as promotional types". TRAI's explanatory memorandum para 39 expressly names "EMI reminders, periodic balance alerts" as service messages resting on inferred consent "deemed valid for the duration / discharge of the contract". So: deny PROMOTIONAL to a fully-blocked number; ALLOW SERVICE_INFERRED while the contract subsists; deny once discharged. A blanket deny is factually wrong and would silently destroy Arm C's numbers while looking like a bug.

### `TCCCPR_PROMO_CONTAMINATION` — severity 84, REGULATORY

**Citation:** TCCCPR 2018 cl.(au), second proviso

**Effective:** 2018-07-19 · **Binds:** sender

Verbatim: "if promotional content is mixed with any type of Transactional or Service Message, such Message shall be treated as a Promotional Message." This is why adding "10% off" to a dunning message flips ALLOW to DENY. The demo beat is legally real.

### `MANDATE_INELIGIBLE` — severity 82, PLATFORM

**Citation:** https://razorpay.com/docs/payments/subscriptions/upi/subsequent-payments/

**Confidence:** PRIMARY

Razorpay's own documented reason->action mapping: mandate_expired / mandate_cancelled / mandate_not_active / debit_instrument_blocked -> "Create a new mandate with the customer." A dead mandate is never retried. The response model already gives it 0.0 success probability -- the policy must not depend on the world being merciful.

### `CARD_RETRY_UNAVAILABLE` — severity 80, PLATFORM

**Citation:** https://razorpay.com/docs/payments/subscriptions/cards/manual-charge/

**Confidence:** PRIMARY

Verbatim, twice in Razorpay's docs: "Manual charging of a domestic card is not supported." Once auth_attempts is exhausted on the card-subscription rail, retry is not merely unwise -- it is UNAVAILABLE. Denying an action the platform cannot perform is not conservatism, it is correctness.

### `RAZORPAY_RECURRING_LIMIT_15K` — severity 78, PLATFORM

**Citation:** https://razorpay.com/docs/payments/subscriptions/settings/

**Confidence:** PRIMARY

Verbatim: "Cards and UPI currently support recurring payments up to Rs 15,000. Charges of higher value would automatically fail for domestic cards." FLAT, with NO category exception. RBI's Rs 1,00,000 ceiling for insurance / mutual funds / credit-card bills is a REGULATORY ceiling that is NOT available on this rail -- it appears in docs/REGULATIONS.md as context only. Do not conflate the two.

### `DISPUTE_HOLD` — severity 76, BUSINESS

**No citation, by schema.** This is our own default.

Opened by payment.dispute.created / .under_review / .action_required; released on .won / .lost / .closed. Chasing money that is formally contested is an own-goal regardless of what the law permits. No money action at all while a dispute is open.

### `ISSUER_DOWN` — severity 70, PLATFORM

**Citation:** https://razorpay.com/docs/webhooks/payloads/payments/#payment-downtime

**Confidence:** PRIMARY

The Payment Downtime API plus payment.downtime.started/.updated/.resolved, with per-instrument granularity (bank, issuer, network, psp incl. bhim, vpa_handle, card_type, flow). bank_technical_error PLUS an active high-severity downtime for that issuer means SUPPRESS contact and do NOT consume an attempt. No generic dunning tool has this.

### `PROMISE_ACTIVE` — severity 65, BUSINESS  *(predicate lands in Session 7)*

**No citation, by schema.** This is our own default.

A customer who has made a dated promise to pay must not be chased before that date. Chasing through a live promise is the single fastest way to earn an opt-out.

### `TCCCPR_TRANSACTIONAL_WINDOW` — severity 60, REGULATORY

**Citation:** TCCCPR 2018 cl.(bt)

**Effective:** 2018-07-19 · **Binds:** sender

Verbatim: a Transactional Message is one sent "in response to Customer initiated transaction within thirty minutes of the transaction". A day-3 dunning message is therefore CATEGORICALLY not transactional. Most fintech decks get this wrong.

### `LADDER_MONOTONE` — severity 55, BUSINESS

**No citation, by schema.** This is our own default.

Intrusiveness must escalate monotonically and may not skip a rung: SILENT_RETRY < SMS < WHATSAPP < VOICE < HUMAN_HANDOFF < WRITE_OFF. This is what "compliant escalation" means to a payments company -- escalation of intrusiveness, not routing by model confidence. VOICE is disabled below and never executes.

### `OUTREACH_BUDGET` — severity 50, BUSINESS

**No citation, by schema.** This is our own default.

At most 3 DISCRETIONARY contacts per customer per ROLLING 30 days, and a rolling spend cap over ALL contacts. Calibrated to Razorpay's own published Payment Link reminder cap of a maximum of 3 (razorpay.com/docs) -- that is a CALIBRATION SOURCE, not a legal citation, which is why this rule is BUSINESS and carries no citation field. Window is rolling, never calendar: a calendar reset creates the month-boundary burst the cap exists to prevent.
exempt_from_count exists because the number this rule is calibrated to is a cap on REMINDERS. A cl.6(a) pre-transaction notification is not a reminder and it is not discretionary: refusing to send it means refusing to debit at all. Counting a mandatory notification against a discretionary-outreach cap made this rule STRICTER than the thing it claims to be calibrated to. It still costs money and it is still counted against max_spend_paise, because the customer still receives it.

### `COOLDOWN_ACTIVE` — severity 45, BUSINESS

**No citation, by schema.** This is our own default.

Minimum gap between consecutive contacts to the same customer. Two messages on the same day reads as harassment whatever the aggregate cap says.

### `TCCCPR_TIME_BAND` — severity 30, REGULATORY

**Citation:** TCCCPR 2018, Schedule-II, item 3, Note-1

**Effective:** 2018-07-19 · **Binds:** sender

Schedule-II -- NOT Schedule I. Schedule-I is the Code of Practice for Entities and contains no time bands. Bands (i) 00:00-06:00, (ii) 06:00-08:00, (iii) 08:00-10:00 and (ix) 21:00-24:00 are default OFF for ALL customers irrespective of registration status. That is why the boundary is 10:00 and not the folk "9 to 9".

### `UPI_AUTOPAY_EXECUTION_WINDOW` — severity 25, PLATFORM

**Citation:** NPCI UPI circular OC-215 / 215-A, 21 May 2025 (enforced 1 Aug 2025), as reported

**Confidence:** REPORTED

Permitted BEFORE 10:00, 13:00-17:00, and AFTER 21:30. Blocks 10:00-13:00 and 17:00-21:30. confidence=REPORTED because npci.org.in returns HTTP 403 to automated fetch and we have NOT read the PDF -- say "as reported" out loud. A MODIFY that fires on a time that is actually permitted is worse than no rule at all, so every boundary is tested on both sides.

### `RECOVERY_AGENT_HOURS` — severity 20, REGULATORY

**Citation:** RBI (Responsible Business Conduct) Directions, 2025, 28 Nov 2025; prior instructions repealed via DOR.RRC.REC.302/33-01-010/2025-26; as amended by circulars notified 6 Aug 2026, in force 1 Jan 2027

**Effective:** 2025-11-28 · **Binds:** lender

Binds RBI-REGULATED LENDERS ONLY -- commercial banks (excluding Payments Banks), AIFIs, NBFCs/HFCs, co-operative banks and ARCs. The circular never mentions payment aggregators or merchants. Implemented behind a default-false flag with a NEGATIVE test asserting it does not fire in the default merchant configuration. Do NOT cite RBI/2022-23/108 as the live instrument -- that is the exact stale-citation error we avoid on the e-mandate side.


---

## Context that is NOT an available behaviour here

- **RBI's Rs 1,00,000 recurring ceiling** for insurance premiums, mutual-fund
  subscriptions and credit-card bill payments (AFA relaxation, e-mandate framework
  cl.8). It is real, and it is **not reachable on a Razorpay rail**: Razorpay
  documents a flat **Rs 15,000** for Cards and UPI recurring with no category
  exception. `RAZORPAY_RECURRING_LIMIT_15K` therefore denies a Rs 50,000 insurance
  mandate, and there is a test named after exactly that case. Conflating the two is
  the most seductive error available in this domain.
- **cl.6(a) binds the ISSUER.** It reaches a merchant-side tool only through cl.10(c):
  *"An acquirer shall ensure compliance with these directions by merchants on-boarded
  by them."* Never describe a merchant debit as "illegal" under 6(a). Say: *"that's an
  issuer obligation, and our acquirer is required under cl.10(c) to make us comply."*
- **cl.11 of RBI/DPSS/2026-27/396 repeals all eight prior e-mandate circulars**
  (2019-2024). Most of the internet still cites DPSS.CO.PD.No.447/2019-20.
- **The e-mandate framework applies to cards / PPI / UPI — NOT NACH or eNACH** (cl.2).
  That is why `PREDEBIT_NOTICE_NOT_MATURE` has an `applies_to_methods` list and why
  the eMandate rail is silent under it.
- **There is no NPCI cap on re-presenting a failed NACH debit.**
  NPCI/2023-24/NACH/001 caps mandate *registration* resubmission only. Our eMandate
  retry count is a **business default** and is labelled as one in
  `config/calibration.yaml`.
- **Arm D's counter is "breaches of encoded policy rules"**, counted by the same
  predicates that assert in CI, on a synthetic population. It is never a legal finding.

## UNVERIFIED

Claims that are **not** on the verified safe list. Nothing here may appear in the
README, in a citation string, or on camera.

- The NPCI UPI AutoPay execution windows (`UPI_AUTOPAY_EXECUTION_WINDOW`) are cited
  at `confidence: REPORTED`. `npci.org.in` returns HTTP 403 to automated fetch and the
  circular PDF has **not** been read. Say **"as reported"** out loud, every time.
- The exact per-lender-class amendment numbers for the 2026 Responsible Business
  Conduct circulars differ by class (Commercial Banks is the Fourth Amendment
  Directions, 2026; NBFCs the Third). Do not state a single amendment number.
- `charge_at` advancing exactly one day per failure is an **inference** from
  observed Razorpay behaviour, not documented behaviour.
