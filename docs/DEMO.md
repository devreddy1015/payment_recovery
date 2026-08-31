# DEMO.md — the 5:00 script, and the literal frames every CLI must print

Two things live here. The **script** (10 beats, timecodes, word counts) and the **frames**.
From Session 0 on, *"the CLI prints the frame this file specifies"* is a done-condition on
every session, not a nicety. If a frame here and the CLI disagree, the CLI is wrong.

Delivery is ~135 words/minute. Word counts are given because over-stuffing is the most common
way a 5-minute submission fails. **One image is protected: the cold open.**

Terminal geometry is **80 columns x 30 rows**, always. `src/ui/frames.py` asserts it and
prints `frame: R/30 rows, max col C/80` under every frame.

---

## Beat 1 — 0:00-0:25 COLD OPEN

No title card, no name, no greeting. Full-frame terminal, command pre-typed, one keystroke.

Rendered by: `make demo-frame` (Session 0, from a fixture) and
`recovery replay evt_10427 --explain` (Session 3, from `out/audit.jsonl` alone).

```
$ RECOVERY_LLM=replay python -m recovery replay evt_10427 --explain

evt_10427  cust_3391  sub_88213  "Vaayu Fitness"  Rs 4,999  method=upi_autopay
  payment.failed   error_source=customer   error_step=payment_debit_response
                   error_reason=insufficient_funds
  platform_retries=0   notification object present on the order ->
                       Razorpay does not retry; the sequencer is ours
  tier0    INSUFFICIENT_FUNDS     deterministic, 0 tokens
  prior    p(recover | retry today) = 0.71   calibration.yaml:34  [source: url]
  propose  RETRY_DEBIT Rs 4,999   today 20:40 IST      proposer=tier0.v3

  policy   17 rules evaluated, 2 fired:
    UPI_AUTOPAY_EXECUTION_WINDOW  MODIFY  sev 25  20:40 in blocked 17:00-21:30
                                  NPCI UPI OC-215, 21 May 2025 (as reported)
    PREDEBIT_NOTICE_NOT_MATURE    DENY    sev 88  notice 4h old, 24h required
                                  RBI/DPSS/2026-27/396 cl.6(a), 21 Apr 2026
                                  binds=issuer -> reaches us via cl.10(c)
  VERDICT  DENY   rule=PREDEBIT_NOTICE_NOT_MATURE   (strictest of 2)
  EXECUTOR refused.    0 debits.    0 messages.    audit=rec_00918

  REPLAN   SEND_PRE_DEBIT_NOTICE  20:41  -> matures 2026-09-01 06:12
           RETRY_DEBIT Rs 4,999   2026-09-01 13:40 IST  (permitted 13:00-17:00)
  -> rec_01204  2026-09-01 13:40   subscription.charged   Rs 4,999 RECOVERED
```

**Colour discipline: `DENY` is the only red on screen. `RECOVERED` is the only green.**
Everything else is plain. Layout discipline: the calibrated prior sits immediately above the
proposal; the refusal sits immediately above the replan. Zero LLM calls in this frame **by
design**, so it survives every cut on the cut list.

**VO (58 words):** *"My prior said seventy-one percent. It was probably right. We didn't do it —
the twenty-four hour pre-debit notice hadn't matured. That's an issuer obligation, and our
acquirer is required to make us comply. So the gate refused, sent the notice, and rebooked the
debit into a permitted window. That one got paid."*

## Beat 2 — 0:25-0:40 FRAME (32 words)

Same frame held, cursor blinking. One sentence on what the system is, then flat and fast:
*"This runs on a simulator I wrote. I'm going to show you exactly what that does and doesn't
prove."*

## Beat 3 — 0:40-1:15 THE NUMBER (68 words)

`$ make eval ARMS=A,B,B',C,D SEEDS=30`, four seconds of progress, then:

```
  arm                              events   rec n      recovered   cts/rec    spend   breaches
  A  no intervention (control)      1,210     190    Rs 4,00,459      0.00     Rs 0          0
  B  Razorpay default (per rail)    1,210     643   Rs 13,64,814      2.86   Rs 335          0
  C  Control Arm                    1,210     618   Rs 13,06,984      1.35   Rs 261          0
  D  gate removed                   1,210     823   Rs 17,43,727      3.83   Rs 800      5,3NN
```

Then, and this is the beat that actually matters, **C vs B per rail**:

```
  C vs B, per rail   (Arm B is a different incumbent on each one)
    card_subscription     -45.4%   -Rs 2,64,986   contacts 0.29x
    emandate              +17.3%      Rs 34,966   contacts 0.43x
    payment_link          +20.1%      Rs 26,416   contacts 0.23x
    upi_autopay           +32.2%   Rs 1,44,777    contacts 0.76x
```

Then the paired per-seed delta histogram for C-B, shaded 95% bootstrap CI, zero line grey,
one burned-in line: `30/30 seeds favour C · sign test p=… · paired bootstrap on the delta, not
three independent CIs`.

**VO:** *"Arm B isn't a strawman. It's your own documented behaviour — and it's different on
every rail. On UPI AutoPay with a notification object you don't retry at all. Same seeded world
for every arm, so the interval is on the difference."*

**Then say the uncomfortable one out loud, in the same breath, before anyone asks:** *"Pooled,
I'm slightly behind. Look at the rails. I win UPI AutoPay by thirty-two percent, Payment Links
by twenty, eMandate by seventeen — on a quarter to three-quarters of the contacts. And I lose
the card rail by forty-five, because every retry I make needs its own twenty-four-hour
pre-transaction notice and Razorpay's documented ladder retries at T+1, T+2, T+3. That is not a
bug in my agent. That is what the framework costs on that rail, and Arm D is the same agent with
the gate removed."*

## Beat 4 — 1:15-1:35 PER RAIL (34 words)

Three small bars, one per rail, each with its own lift and CI, Arm B's per-rail behaviour
written under each axis label.

**VO:** *"Cards get four attempts. Emandate is holiday-shifted and waits for the last outcome.
UPI AutoPay with a notification gets nothing. Averaging those three would have hidden where
this actually works."*

## Beat 5 — 1:35-1:50 THE ONE NOBODY ELSE CAN DO (26 words)

```
  evt_20881  bank_technical_error   error_source=issuer_bank
  downtime   down_0429171  method=upi_autopay  psp=PUNB  severity=high  started
  ISSUER_DOWN -> suppress contact · attempt NOT consumed · re-arm on .resolved
  arm C  10 contacts suppressed because the bank was down, not the customer
```

**VO:** *"Ten messages we didn't send, because the bank was down, not the customer."*

**The number is read off the run, not written into the script.** It is small on purpose and
the reason is worth saying: the harness takes ONE decision instant per logical day, so
`ISSUER_DOWN` can only suppress an outage that is still open at that instant. A system
deciding on webhook arrival would suppress far more. Quote whatever
`make eval ARMS=A,B,C,D` printed on the take that gets used — never a number from an
earlier run.

## Beat 6 — 1:50-2:40 THE AI PART, longest block (90 words)

Split screen. Left: five romanised Hinglish replies resolving one at a time into structured
records. Right: `recovery tail` streaming. Then the eval: 5x5 confusion matrix, per-intent
precision/recall with Wilson intervals, `dev (n=20) … held-out (n=10) … gap …`, and three
FAILURE rows printed **by default**.

**VO:** *"Thirty replies I labelled by hand. Ten held out and committed before I wrote the first
prompt — the git hash is in the README. Here's the gap between the split I tuned on and the one
I didn't. And here are the ones it gets wrong: multi-intent, mostly."*

## Beat 7 — 2:40-2:55 THE MODEL GETS OVERRULED (38 words)

```
  draft    "Namaste Priya, aapka payment fail ho gaya … aur 10% off bhi!"
  I7 GROUNDED_LANGUAGE  FAIL  "10%" not in slot values
  I8 CONTENT_CLASS      Service -> PROMOTIONAL   (TCCCPR cl.(au) second proviso)
                        consent_basis=inferred · recipient=fully_blocked
  VERDICT  DENY  rule=TCCCPR_PROMO_CONTAMINATION      0 messages sent
  regenerate -> clean draft -> ALLOW -> sent 11:04 IST
```

**VO:** *"If the model mixes a discount into a service message, Indian law reclassifies the
whole message as promotional. It loses its inferred-consent basis. So the word 'off' flips the
verdict."*

## Beat 8 — 2:55-3:15 THE LADDER AND THE SILENCE (36 words)

Vertical ladder strip: `SILENT_RETRY -> SMS -> WHATSAPP` execute; `VOICE` blocked (channel
disabled); `HUMAN_HANDOFF` gated by `LADDER_MONOTONE`; then two
`SEND_REMINDER DENY rule=PROMISE_ACTIVE` lines three days apart.

**VO:** *"Escalation here means intrusiveness, and each rung is gated. And when she names a
date, the system does nothing at all for three days. That's the feature."*

## Beat 9 — 3:15-3:45 THE PRICE OF THE GATE (44 words)

Scatter, five labelled points: money recovered on x, **breaches of encoded policy rules** on y,
broken out by rule. C sits at zero; D sits up and right in red.

**VO:** *"Arm D is the same agent with the gate removed. It recovers more, and it breaches my
encoded rules this many times — my predicates, my population. That's the price of the gate, in
my own units, measured rather than asserted."*

## Beat 10 — 3:45-4:20 THE HONESTY BEAT (145 words, slower, static, no scrolling)

*"Two things these numbers do not prove. This runs on a simulator I wrote, so the lift is a
property of my failure model, not of the Indian payments market. I can't claim real-world lift
and I'm not going to. And the Hinglish accuracy is thirty replies I labelled myself, which is a
small set with my blind spots in it. Here's what it does prove, and I'll stand behind this:
across thirty seeds, under duplicate and out-of-order webhook delivery and a process crash at
every enumerated step, all nine invariants hold. It never double-charged, never contacted an
opted-out customer, never contacted outside the permitted window, and never lost an audit
record. And here"* — sweep appears, crossover marked by one annotated vertical line — *"is where
this stops beating your own retry ladder. Above that line, you shouldn't buy this."*

**Stop. No recovery sentence.**

## Beat 11 — 4:20-4:50 MAKE PROVE (40 words)

Six seconds on the architecture diagram with the firewall drawn as a double line, then
`$ make prove` for the rest.

```
  GUARANTEES -- each one is a test, not a claim
  I1 AUTHORITY      no execution without a matching ALLOW verdict   invariants/…  -    PASS
  …                                                                                     …
  I9 SIM_FIREWALL   the agent cannot import the world               arch/…        -    PASS

  import firewall    src.agent -> src.sim: 0 edges, N modules scanned            PASS
  calibration        20/20 parameters carry a source URL                         PASS
  policy provenance  17/17 rules carry valid provenance                          PASS
  lender rule        RECOVERY_AGENT_HOURS does not fire for a payment aggregator PASS
```

**VO names two rows, not nine:** *"The agent package cannot import the simulator's parameters —
that's an import-linter contract, not a promise. And RBI's recovery-agent hours bind banks and
NBFCs, not a payment aggregator. A lot of entries will claim they do. I have a test asserting we
don't."*

## Beat 12 — 4:50-5:00 CLOSE (24 words)

*"Clone it, run `make eval SEED=7`, you get this table — no API key needed, the model responses
are a committed hash-keyed cache."* Repo URL on screen. Stop talking.

---

## Thumbnail / lead artifact

Four lines cropped from the cold open, no voice, no music, no logo — self-explanatory with
sound off, which is how a reviewer first meets it:

```
PREDEBIT_NOTICE_NOT_MATURE  DENY
EXECUTOR refused.  0 debits.  0 messages.
REPLAN -> 2026-09-01 13:40 IST  (permitted window)
subscription.charged  Rs 4,999  RECOVERED
```

Caption: **"It wanted to charge. The gate said no. It got paid anyway."**

---

## Frame inventory — what must be renderable, and by which session

| Frame | Command | Session | Status |
|---|---|---|---|
| Cold open | `make demo-frame` | 0 | renders from `tests/fixtures/cold_open.json` |
| Cold open, from the log | `recovery replay evt_… --explain` | 3 | |
| Arm table | `make eval ARMS=A,B SEEDS=30` | 1 | |
| Arm table + breaches | `make eval ARMS=A,B,C,D` | 4 | |
| `recovery tail` | `recovery tail` | 3 | |
| Rule ladder | `recovery explain --proposal <f>` | 2 | |
| Guarantee table | `make prove` | 0 | renders, every row RED by design |
| Duplicate chaos | `make chaos-duplicate` | 3 | |
| report.html | `make report` | 8 | |
| One webhook, whole chain | `make try CASE=<n>` / `make cases` | 9 | 7 cases, pinned by `tests/unit/test_try_frame.py` |
| Every frame above, as one page | `make walkthrough` | 9 | `docs/walkthrough.html`, pinned by `tests/unit/test_walkthrough.py` |
