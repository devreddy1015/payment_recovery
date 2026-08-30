# Fact-check register

Produced by an adversarial fact-checking pass over the claims made by the research agents.
Every claim below was independently re-verified against primary sources (RBI circulars, NPCI
circulars, TRAI regulations, the DPDP Act and Rules, and Razorpay's own published docs).

**This file is the source material for `docs/REGULATIONS.md`.** The rule is simple and
absolute: a claim may appear in the repo, in `config/policy.yaml`, in the README or in the
pitch **only if it appears in the SAFE list below**. Anything in the FORBIDDEN list is banned
from every artifact, including spoken commentary during the demo.

Three independent design agents each committed errors from the FORBIDDEN list — the exact
class of mistake the project claims to avoid. Treat that as evidence the list is necessary,
not as evidence the agents were careless.

---

## SAFE TO CLAIM — verified, with the citation to use

- The RBI 'Digital Payments – E-mandate Framework, 2026' (RBI/DPSS/2026-27/396 / CO.DPSS.POLC.No.S56/02.14.003/2026-27, 21 April 2026, effective immediately) is the live consolidated law, and its clause 11 repeals all eight prior e-mandate circulars from 2019–2024. Quoting the repeal table by name is a genuine credibility win — the whole internet still cites DPSS.CO.PD.No.447/2019-20.
- Clause 6(a) verbatim: 'An issuer shall send a pre-transaction notification to the customer, at least 24 hours prior to the actual charge / debit', with the five mandatory contents in 6(b), customer channel choice in 4(d), and FASTag/NCMC as the ONLY exemptions in 6(d). Clause 7 makes the post-transaction notification mandatory and — new in 2026, per the circular's own footnote — it must carry grievance-redressal details.
- Clause 8 AFA thresholds: ₹15,000 per transaction generally, ₹1,00,000 for insurance premiums, mutual fund subscriptions and credit card bill payments. And the history: ₹2,000 (Aug 2019) → ₹5,000 (Dec 2020) → ₹15,000 (Jun 2022) → ₹1,00,000 for those three categories (Dec 2023). The ₹2,000 origin is verbatim in the 2019 circular; most secondary sources get this wrong and you will be right.
- Clause 10(c) verbatim: 'An acquirer shall ensure compliance with these directions by merchants on-boarded by them.' Say it exactly this way — obligations sit on the issuer, the acquirer polices its merchants. That is the honest hook connecting the framework to a merchant-side tool.
- TCCCPR 2018 default quiet hours: bands 00:00–06:00, 06:00–08:00, 08:00–10:00 and 21:00–24:00 are default OFF for all customers regardless of registration, so the default permitted window is 10:00–21:00 IST — stricter and better sourced than the folk '9 to 9'. Cite it as Schedule-II, item 3, Note-1.
- The promotional-contamination rule, verbatim from the 2025 amendment: 'if promotional content is mixed with any type of Transactional or Service Message, such Message shall be treated as a Promotional Message.' The live demo where adding '10% off' flips ALLOW to DENY is legally real.
- The 30-minute transactional window, verbatim: a Transactional Message is one sent 'in response to Customer initiated transaction within thirty minutes of the transaction'. A day-3 dunning message is therefore categorically not transactional — most fintech decks get this wrong.
- The 90-day consent bar, verbatim: 'the Sender shall be allowed to re-acquire consent of such customer only after ninety (90) days from the date of revoking consent or opting-out.' A real regulatory number, not an invented cooldown.
- DND is not an automatic DENY — but say it with the 2025 amendment's own words: FULLY BLOCK now blocks only 'service types of Commercial Communications requiring Explicit Consent as well as promotional types', and TRAI's explanatory memorandum para 39 expressly names 'EMI reminders, periodic balance alerts' as service messages resting on inferred consent 'deemed valid for the duration/ discharge of the contract between the sender and the customer.'
- The DLT content-template constraints as a legal grounding for template grammar: templates are capped at three variables absent recorded justification, each variable must be pre-tagged and carry nothing outside its pre-tagged purpose, a minimum thirty percent of characters must be fixed content, and one template may not be linked to more than one header. This is stronger and more specific than 'DLT requires registered templates'.
- The 8:00 a.m.–7:00 p.m. recovery calling restriction binds RBI-REGULATED LENDERS only — commercial banks (excluding Payments Banks), AIFIs, NBFCs/HFCs, co-operative banks and ARCs — and the circular never mentions payment aggregators or merchants. Implement it as an optional lender-mode constraint, off by default. Cite the RBI (…– Responsible Business Conduct) Directions, 2025 of 28 Nov 2025 as the live instrument, with the 12 Aug 2022 circular as its ancestor.
- There is NO NPCI cap on re-presenting a failed NACH debit. NPCI/2023-24/NACH/001 (4 May 2023, effective 1 July 2023) caps resubmission of a rejected MANDATE REGISTRATION only, matched on five fields, with the ACK 'Mandate representation is not allowed! Max allowed limit exceeded.' Say MAX_RETRIES for NACH is a business-practice default. This honest limitation is an asset, not a weakness.
- DPDP s.7 is a closed list of nine legitimate uses with no GDPR-style legitimate-interests ground and no debt-collection carve-out, and s.7(a) — processing for the specified purpose the data principal voluntarily provided her data for, absent an indication she does not consent — is the actual lawful basis for dunning, which self-terminates the moment she objects. That is the real legal mechanism behind OPT_OUT.
- DPDP Rules 2025 phasing: notified 13 Nov 2025 (gazetted 14 Nov), Board constituted 13 Nov 2025, Consent Manager framework 13 Nov 2026, full substantive compliance 13 May 2027. 'We are building to the May 2027 standard ahead of the deadline' is the honest and impressive framing.
- Card-on-file tokenisation, verbatim: 'no entity in the card transaction / payment chain, other than the card issuers and / or card networks, shall store the actual card data'; merchants and PAs keep only the last four digits and the issuer name; and 'the token shall be unique for a combination of card, token requestor and merchant.' Still live — the PA Master Direction 2025 did not repeal it. 'Just retry the card' is often not an available action at all.
- Razorpay already auto-retries — T+1, T+2, T+3, pending between attempts, halted after exhaustion, with emandate holiday-shifted and gated on the previous payment's outcome. Position above this layer; make Arm B literally be this behaviour so the reported lift is incremental.
- Razorpay already sends email and SMS at ten subscription lifecycle stages with a working Update Card link and a hosted Update Payment Method page (Card→Card/UPI/Emandate), governed by `customer_notify` whose default is true. Do not pitch 'we message customers when payments fail'.
- The retry count and schedule are not merchant-configurable — Subscriptions → Settings exposes payment-method enablement and nothing else. This is the cleanest white space in the deck.
- 'Manual charging of a domestic card is not supported.' Verbatim, twice, in Razorpay's own docs. For the dominant Indian case, retry is not merely unwise — it is unavailable.
- 'Optimizer rules apply only for the first-time registration payment. All subsequent debits happen on the same terminal used for registration payment. Optimizer Rules will not be applicable for subsequent payments.' Quote all three sentences to kill the 'isn't this Optimizer?' objection.
- 'We will not attempt any retry if the debit fails for tokens with the notification object in the created order. You should manually retry the debit attempt.' This is the one documented configuration where the retry sequencer is legitimately yours to build — frame the demo around it.
- Razorpay's own documented reason→action mapping, verbatim: mandate_paused → 'Ask the customer to resume the mandate & retry'; mandate_expired / mandate_cancelled / mandate_not_active / debit_instrument_blocked → 'Create a new mandate with the customer'; insufficient_funds → 'Ask the customer to add balance to their account and retry'; transaction_limit_exceeded → 'Reach out to the customer to collect the amount.' Adopt it verbatim.
- Razorpay documents its own catch-alls: for both `payment_failed` and `card_declined`, 'Razorpay may not have access to specific details regarding the failure reason, as customer banks typically do not provide such information'; and `payment_cancelled` is documented under two distinct causes, customer-cancelled and bank downtime. That is a vendor-defined, non-arbitrary AMBIGUOUS bucket.
- The Payment Downtime API and the three payment.downtime.* webhooks with per-instrument granularity (bank, issuer, network, psp, vpa_handle, card_type, flow). The 'bank_technical_error plus an active high-severity downtime for that issuer means suppress contact' rule is genuinely differentiating and no generic dunning tool has it.
- Razorpay's own published contact discipline: Payment Link reminders are capped at a maximum of 3 and 'are sent only between 11AM–12PM and 3PM–5PM', schedulable 3/2/1 days before expiry or 3/7/10 days after issue. Use these exact numbers for QUIET_HOURS and OUTREACH_BUDGET and cite them.
- `auth_attempts` is a vendor-supplied retry counter — 1 on the first subscription.pending, 4 on subscription.halted — documented as 'the number of times the charge for the current billing cycle has been attempted on the card'. Read it off the event rather than keeping your own count.
- The `payment.failed` payload flattens error fields onto the payment entity as error_code / error_description / error_source / error_step / error_reason rather than nesting them, and amounts are in paise. Getting this right is exactly what an invented schema gets wrong.
- `cancelled` is terminal ('Once cancelled, a Subscription cannot be restarted') and halted→active recovery silently forfeits the skipped invoice ('the previous charges are not re-attempted. Only future payments are charged automatically'). That forfeited invoice is a concrete revenue-slipping-away story.
- Test mode genuinely suffices: the listed test cards force eight-plus exact error reasons, the mock bank page requires clicking failure, 'Charge this now' lets you choose the outcome and failing four times halts the subscription, and webhook setup uses OTP 754081. Capture real payloads as schema-conformance fixtures.
- Webhook integrity: X-Razorpay-Signature is HMAC-SHA256 over the RAW body — 'Do not parse or cast the webhook request body' — endpoints must return 2XX within 5 seconds, and on failure Razorpay retries with exponential backoff for 24 hours and then disables the webhook. A signature gate plus that disable behaviour is a strong, native chaos-test story.
- 'Cards and UPI currently support recurring payments up to ₹15,000. Charges of higher value would automatically fail for domestic cards.' Verbatim from Razorpay's Subscriptions Settings page — a deterministic, arithmetic Tier-0 rule.
- The UPI Collect flow is deprecated effective 28 February 2026 per NPCI, as restated in Razorpay's docs, with UPI Mandate execute/modify/revoke operations exempt. So never propose a collect request to a VPA as a new-payment recovery action, but mandate-based recovery remains valid.

---

## FORBIDDEN — never say these

Each item is a claim that a Razorpay engineer or a payments lawyer could falsify on the spot.
Several are stale-threshold errors, several misattribute a rule that binds regulated lenders
to payment aggregators, and several cite a secondary compilation as if it were primary.

- Do NOT say 'Razorpay initiates pre-debit notifications ~36 hours ahead' or that 36 hours is Razorpay's safety margin over the 24-hour rule. No such figure exists in Razorpay's docs. The researcher conflated it with 'it may take between 24-36 hours for the subsequent payment to reflect on your Dashboard', which is a settlement-visibility window. The real numbers are: `payment_after` defaults to 25 hours after the pre-debit notification is delivered, and Razorpay recommends sending the notification 48 hours before the debit date. A payments engineer will know this.
- Do NOT cite the nine TRAI time bands or the eight NCPR content categories as 'Schedule I'. They are in SCHEDULE-II (CoP-Preference). Schedule-I is the Code of Practice for Entities and contains no time bands and no content categories.
- Do NOT say the 2025 TCCCPR amendment introduced the inferred-consent exception to 'Fully blocked'. That exception has been in clause (z) since the ORIGINAL 2018 regulation; the 2025 substitution only added the Government Message carve-out. And do NOT attribute the 'duration / discharge of the contract' language to explanatory memorandum para 13-14 — it is para 39, and it also appears as an operative proviso inserted after clause (ah).
- Do NOT assert that regulation 3, as substituted in 2025, requires registered CONTENT TEMPLATES. Substituted reg 3(1) covers only registered headers and special-series number resources. The template-registration requirement lives in the Schedules and Codes of Practice, not reg 3.
- Do NOT present a dunning message's classification as Service-limb-(i) as settled law. Limb (ii) — messages 'to facilitate or complete a commercial transaction involving the ongoing purchase or the use' — is a competing and arguably better textual fit, and it requires explicit consent valid for only seven days. Say what TRAI actually says (EM para 39 names EMI reminders) rather than asserting the classification.
- Do NOT cite RBI/2022-23/108 dated 12 August 2022 as the current, in-force instrument on recovery agents. RBI's 28 November 2025 consolidation issued lender-class 'Responsible Business Conduct' Directions, 2025 with prior RBC instructions repealed via DOR.RRC.REC.302/33-01-010/2025-26. This is the exact stale-citation failure the team is trying to avoid on e-mandate — do not commit it on the recovery-agent side.
- Do NOT describe the RBI Responsible Business Conduct amendments as drafts 'expected 1 July 2026'. They were NOTIFIED on 6 August 2026 across nine lender-class circulars (Commercial Banks RBI/2026-27/223; NBFCs RBI/2026-27/230) and come into effect 1 January 2027. Nor are they uniformly the 'Second Amendment' — Commercial Banks is the Fourth Amendment Directions, 2026 and NBFCs the Third. The contact window is settled at 08:00–19:00.
- Do NOT present the full 30-plus NACH return/reject code table as verified NPCI ground truth. npci.org.in returns HTTP 403 to every automated fetch; the enumeration traces to a secondary compilation of NPCI Circular 274 from FY2017-18, and NPCI/2024-25/NACH/006 (Nov 2024) shows the code sets do churn — it added 20, revised 33 and removed 22. Use the table internally; do not put it on a slide as primary-sourced.
- Do NOT cite the NPCI UPI AutoPay windows or the '1 execution + 3 retries' cap as primary-sourced. They are corroborated only by secondary reporting of NPCI UPI circular OC-215/215-A dated 21 May 2025 (enforced 1 Aug 2025); the NPCI PDF is unreachable. Say 'as reported'. Also check NPCI UPI OC No. 223 of 7 October 2025, which further enhanced UPI AutoPay, before quoting AutoPay mechanics as current.
- Do NOT say '~95 documented Razorpay reason values'. errors/payments/list.md currently has 123 rows (70 Bad Request, 53 Gateway). And do not source `insufficient_fund` (singular) or `invalid_otp` to that list — they appear only in the test-card table and the sample response respectively.
- Do NOT claim Razorpay documents a three-value `code` enum {BAD_REQUEST_ERROR, GATEWAY_ERROR, SERVER_ERROR}. The docs describe `code` only as 'Type of the error' and enumerate nothing; `server_error` is a REASON, not a code.
- Do NOT put `server_error` in the 'Razorpay says it carries no diagnostic information' bucket. It is documented as 'Technical error at Razorpay's server' — which is diagnostic and points at Razorpay. Keep the ambiguous set to payment_failed, card_declined, payment_declined and payment_cancelled.
- Do NOT say Razorpay documents `payment_stopped_by_court_order` as a stop-chasing case. Its documented Next Step is 'Please ask customer to try with another bank account.' The DENY verdict there is your policy choice, not Razorpay's — present it that way.
- Do NOT say 'Razorpay notifies at 8 subscription lifecycle stages' while listing ten. The docs show ten. The claim contradicted itself and someone will count.
- Do NOT list only three PSP values for the downtime instrument. Razorpay documents four — google_pay, phonepe, paytm and bhim — and the entity also carries `card_type` and `flow`, which the researcher's field list omitted.
- Do NOT state as documented fact that `charge_at` advances by exactly one day per failure. It is nowhere in the docs, and the sample subscription.pending and subscription.halted payloads are unrelated subscriptions whose charge_at values differ by 29 days. Present it as an inference from the T+1/T+2/T+3 ladder.
- Do NOT present the subscription status enum as exhaustively eight values without noting `paused`. The States page lists it, subscription.paused/.resumed webhooks exist, and a sample payload carries "status": "paused".
- Do NOT key the Tier-0 classifier strictly on the documented per-method `source` enum with no fallback. Razorpay's own `payment.failed` sample for netbanking carries error_source 'bank', which is not in the documented netbanking source list. Tolerate out-of-enum values.
- Do NOT claim in the same breath that manual charging of a domestic card is impossible AND that manual invoice charging is a live money lever, without acknowledging the tension. Razorpay's docs say both; the domestic-card exclusion limits which instruments the invoice lever actually reaches.
- Do NOT say Razorpay supports ₹1,00,000 recurring charges for insurance, mutual funds or credit-card bills. ₹1,00,000 is RBI's regulatory ceiling for those categories; Razorpay's own Settings doc states a flat ₹15,000 platform limit for Cards and UPI recurring with no category exception.
- Do NOT claim the E-mandate Framework 2026's 24-hour pre-debit notification governs NACH or eNACH debits. Clause 2 limits applicability to recurring transactions 'using cards / PPI / UPI'.
- Do NOT repeat the ₹50,000 UPI Autopay merchant-debit cap, or the claim that a mandate is automatically revoked if the first presentation fails. Neither is traceable to any NPCI circular; both come from single vendor docs and both conflict with rules that ARE verified.

---

## Standing rules

1. **Provenance is machine-checked.** Every rule in `config/policy.yaml` carries
   `basis ∈ {REGULATORY, PLATFORM, BUSINESS}`. `REGULATORY` requires a document number, clause,
   effective date and who it binds, cross-checked against `docs/REGULATIONS.md`. `PLATFORM`
   requires a `razorpay.com/docs` URL. `BUSINESS` must carry **no** citation and instead carries
   a free-text rationale. A schema test enforces all three.
2. **Do not upgrade a BUSINESS default into a REGULATORY claim** because it sounds better.
   The NACH retry cap and the 3-contact cap are BUSINESS. Saying so out loud is a credibility
   gain, not a loss.
3. **Re-verify before the pitch.** Several instruments here have effective dates in the future
   (DPDP full compliance 13 May 2027; RBI Responsible Business Conduct amendments in force
   1 Jan 2027). State them as forthcoming, never as currently binding.
4. **When a source could not be reached, say "as reported".** npci.org.in returns HTTP 403 to
   automated fetches; anything traced only to a secondary compilation is marked as such above
   and must be spoken that way.
