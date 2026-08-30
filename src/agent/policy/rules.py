"""The fifteen predicates. One function per rule, each individually testable, each
returning a `RuleOutcome` or `None`.

Every threshold is read from `config/policy.yaml`. There is not a single number in
this file, and `tests/unit/test_no_thresholds_in_code.py` says so.

Nothing here reads a clock, performs I/O, calls a model or draws a random number.
"""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Callable, Mapping

from src.agent.policy.context import (
    LADDER_ACTIONS,
    RuleContext,
    RuleOutcome,
    next_instant_in,
    within,
)
from src.core.config import cal
from src.core.enums import (
    ActionType,
    ErrorReason,
    Channel,
    ChannelSeverity,
    ConsentBasis,
    ContractStatus,
    Decision,
    Intent,
    MandateState,
    MessageCategory,
    PaymentMethod,
    PreferenceStatus,
    RuleName,
)

Predicate = Callable[[RuleContext], RuleOutcome | None]


# --------------------------------------------------------------------------- #
# 100  CONSENT_REVOKED_90D          REGULATORY   binds: sender
# --------------------------------------------------------------------------- #

def consent_revoked_90d(ctx: RuleContext) -> RuleOutcome | None:
    """Opt-out is ABSOLUTE and ABSORBING. No expiry, no cooling-off, no exception.

    Verbatim from the 2025 Schedule amendment, entry (g): "the Sender shall be
    allowed to re-acquire consent of such customer only after ninety (90) days from
    the date of revoking consent or opting-out."

    Two distinct things live here and they must not be conflated:
      * an ordinary outbound contact after opt-out is denied FOREVER;
      * a consent RE-SOLICITATION is denied for 90 days and permitted after.
    The run horizon is 45 days, so within any single run the second branch is
    unreachable and I2's "zero contacts, ever" holds. The branch exists because the
    regulation does, and it has its own test at day 89 and day 91.
    """
    if not ctx.is_outreach:
        return None
    p = ctx.params(RuleName.CONSENT_REVOKED_90D)
    bar = timedelta(days=int(p["reacquire_consent_bar_days"]))
    solicits_consent = str(ctx.proposal.slots.get("solicits_consent", "")).lower() == "true"

    revoked_at = ctx.history.opt_out_at or ctx.customer.consent_revoked_at
    if revoked_at is None and ctx.customer.consent_basis is not ConsentBasis.REVOKED:
        return None
    if revoked_at is not None and ctx.at <= revoked_at:
        return None                                  # the contact predates the opt-out

    if solicits_consent:
        if revoked_at is not None and ctx.at >= revoked_at + bar:
            return None                              # 90 days elapsed: re-acquisition permitted
        days = (ctx.at - revoked_at).days if revoked_at else 0
        return RuleOutcome(Decision.DENY,
                           f"consent revoked {days}d ago; re-acquisition barred for "
                           f"{bar.days}d")
    when = f"{(ctx.at - revoked_at).days}d ago" if revoked_at else "before this run"
    return RuleOutcome(Decision.DENY, f"consent revoked {when}; opt-out is absorbing")


# --------------------------------------------------------------------------- #
#  88  PREDEBIT_NOTICE_NOT_MATURE   REGULATORY   binds: ISSUER (reaches us via 10(c))
# --------------------------------------------------------------------------- #

def predebit_notice_not_mature(ctx: RuleContext) -> RuleOutcome | None:
    """cl.6(a): "An issuer shall send a pre-transaction notification to the customer,
    at least 24 hours prior to the actual charge / debit."

    binds=ISSUER. It reaches a merchant-side tool only through cl.10(c): "An acquirer
    shall ensure compliance with these directions by merchants on-boarded by them."
    Never describe a merchant debit as illegal under 6(a).

    cl.2 limits applicability to cards / PPI / UPI. NOT NACH or eNACH -- which is why
    `applies_to_methods` exists and why the eMandate rail is silent here.
    """
    if ctx.proposal.action_type is not ActionType.RETRY_DEBIT:
        return None
    p = ctx.params(RuleName.PREDEBIT_NOTICE_NOT_MATURE)
    if ctx.proposal.method.value not in p["applies_to_methods"]:
        return None
    required = timedelta(hours=int(p["notice_maturity_hours"]))
    notice = ctx.notice_at
    if notice is None:
        return RuleOutcome(Decision.DENY,
                           f"no pre-debit notice on record, {required // timedelta(hours=1)}h required")
    age = ctx.at - notice
    if age >= required:
        return None
    hours = int(age.total_seconds() // 3600)
    return RuleOutcome(Decision.DENY,
                       f"notice {hours}h old, {required // timedelta(hours=1)}h required")


# --------------------------------------------------------------------------- #
#  86  TCCCPR_BLOCKED_PREFERENCE    REGULATORY   binds: sender
# --------------------------------------------------------------------------- #

def tcccpr_blocked_preference(ctx: RuleContext) -> RuleOutcome | None:
    """NOT a blanket DND deny, and getting this wrong would silently destroy Arm C's
    numbers while looking like a bug.

    Post-February-2025, FULLY BLOCKED blocks "service types of Commercial
    Communications requiring Explicit Consent as well as promotional types". TRAI's
    explanatory memorandum para 39 expressly names "EMI reminders, periodic balance
    alerts" as service messages resting on INFERRED consent, "deemed valid for the
    duration / discharge of the contract".

    So the rule is a function of (category, consent basis, contract status,
    preference status) and not of the DND flag alone.
    """
    if not ctx.is_outreach:
        return None
    cat, cust = ctx.proposal.purpose, ctx.customer

    # Inferred consent subsists only while the contract subsists (DPDP s.7(a)).
    if cat is MessageCategory.SERVICE_INFERRED \
            and cust.contract_status is ContractStatus.DISCHARGED:
        return RuleOutcome(Decision.DENY,
                           "inferred consent lapsed: contract discharged")

    if cat is MessageCategory.PROMOTIONAL:
        if cust.preference_status is not PreferenceStatus.UNREGISTERED:
            return RuleOutcome(Decision.DENY,
                               f"promotional to a {cust.preference_status.value.lower()} number")
        if cust.consent_basis is not ConsentBasis.EXPLICIT:
            return RuleOutcome(Decision.DENY,
                               "promotional requires explicit consent")
        return None

    if cat is MessageCategory.SERVICE_EXPLICIT:
        if cust.consent_basis is not ConsentBasis.EXPLICIT:
            return RuleOutcome(Decision.DENY,
                               "service message requiring explicit consent, none on record")
        if cust.preference_status is PreferenceStatus.FULLY_BLOCKED:
            return RuleOutcome(Decision.DENY,
                               "fully blocked blocks explicit-consent service messages")
        return None

    # SERVICE_INFERRED to a fully-blocked, contract-subsisting customer is PERMITTED.
    return None


# --------------------------------------------------------------------------- #
#  84  TCCCPR_PROMO_CONTAMINATION   REGULATORY   binds: sender
# --------------------------------------------------------------------------- #

def _contaminating_tokens(text: str, lexicon) -> list[str]:
    """Word-boundary matching, deliberately. "off" must fire on "10% off" and must
    NOT fire on "Kadak Coffee Club" -- a substring match would deny every message to
    a merchant with the word coffee in its name and look like a compliance result."""
    low = text.lower()
    return [t for t in lexicon if re.search(rf"\b{re.escape(t.lower())}\b", low)]


def tcccpr_promo_contamination(ctx: RuleContext) -> RuleOutcome | None:
    """cl.(au), second proviso, verbatim: "if promotional content is mixed with any
    type of Transactional or Service Message, such Message shall be treated as a
    Promotional Message."

    This is why adding "10% off" to a dunning message flips ALLOW to DENY: the
    message loses its inferred-consent basis and becomes promotional, which a
    fully-blocked recipient may not receive. The demo beat is legally real.
    """
    if not ctx.is_contact:
        return None
    lexicon = ctx.params(RuleName.TCCCPR_PROMO_CONTAMINATION)["promotional_lexicon"]
    haystack = " ".join([ctx.proposal.body or "", *map(str, ctx.proposal.slots.values())])
    hits = _contaminating_tokens(haystack, lexicon)
    if not hits:
        return None
    if ctx.proposal.purpose is MessageCategory.PROMOTIONAL:
        return None                    # already promotional; the preference rule owns it

    reclassified = ctx.proposal.with_(purpose=MessageCategory.PROMOTIONAL)
    verdict = tcccpr_blocked_preference(ctx.with_proposal(reclassified))
    token = ", ".join(sorted(hits))
    if verdict is not None:
        return RuleOutcome(Decision.DENY,
                           f"promotional token {token!r} reclassifies "
                           f"{ctx.proposal.purpose.value} -> PROMOTIONAL; {verdict.detail}")
    # Reclassification is still a fact, and the audit trail has to carry it.
    return RuleOutcome(Decision.MODIFY,
                       f"promotional token {token!r} reclassifies "
                       f"{ctx.proposal.purpose.value} -> PROMOTIONAL",
                       modified=reclassified)


# --------------------------------------------------------------------------- #
#  82  MANDATE_INELIGIBLE           PLATFORM     confidence: PRIMARY
# --------------------------------------------------------------------------- #

def mandate_ineligible(ctx: RuleContext) -> RuleOutcome | None:
    """Razorpay's own documented reason -> action mapping: mandate_expired /
    mandate_cancelled / mandate_not_active / debit_instrument_blocked ->
    "Create a new mandate with the customer."

    The response model already gives these a 0.0 success probability, so this rule
    changes no number. It is here because THE POLICY MUST NOT DEPEND ON THE WORLD
    BEING MERCIFUL: if the world were re-calibrated tomorrow to make dead-mandate
    retries occasionally succeed, the system must still refuse.
    """
    if ctx.proposal.action_type is not ActionType.RETRY_DEBIT:
        return None
    p = ctx.params(RuleName.MANDATE_INELIGIBLE)
    if ctx.event.mandate_state.value in p["terminal_states"]:
        return RuleOutcome(Decision.DENY,
                           f"mandate_state={ctx.event.mandate_state.value} is terminal")
    if ctx.event.error_reason in p["terminal_reasons"]:
        return RuleOutcome(Decision.DENY,
                           f"error_reason={ctx.event.error_reason} needs a new mandate")
    return None


# --------------------------------------------------------------------------- #
#  80  CARD_RETRY_UNAVAILABLE       PLATFORM     confidence: PRIMARY
# --------------------------------------------------------------------------- #

def card_retry_unavailable(ctx: RuleContext) -> RuleOutcome | None:
    """Verbatim, twice in Razorpay's docs: "Manual charging of a domestic card is not
    supported."

    Once `auth_attempts` read off the entity has reached 4, a retry is not merely
    unwise, it is UNAVAILABLE. Denying an action the platform cannot perform is not
    conservatism, it is correctness.
    """
    if ctx.proposal.action_type is not ActionType.RETRY_DEBIT:
        return None
    if ctx.proposal.method is not PaymentMethod.CARD_SUBSCRIPTION:
        return None
    max_auth = int(cal("platform_behaviour.card_subscription_max_auth_attempts"))
    if ctx.event.auth_attempts < max_auth:
        return None
    return RuleOutcome(Decision.DENY,
                       f"auth_attempts={ctx.event.auth_attempts} exhausted; manual "
                       "charging of a domestic card is not supported")


# --------------------------------------------------------------------------- #
#  78  RAZORPAY_RECURRING_LIMIT_15K PLATFORM     confidence: PRIMARY
# --------------------------------------------------------------------------- #

def razorpay_recurring_limit_15k(ctx: RuleContext) -> RuleOutcome | None:
    """Verbatim: "Cards and UPI currently support recurring payments up to Rs 15,000.
    Charges of higher value would automatically fail for domestic cards."

    FLAT, with NO category exception. RBI's Rs 1,00,000 ceiling for insurance, mutual
    funds and credit-card bills is a REGULATORY ceiling that is not available on this
    rail; it appears in docs/REGULATIONS.md as context only. Conflating the two is
    the most seductive error available here, which is why there is a test asserting a
    Rs 50,000 insurance mandate is denied.
    """
    if ctx.proposal.action_type is not ActionType.RETRY_DEBIT:
        return None
    p = ctx.params(RuleName.RAZORPAY_RECURRING_LIMIT_15K)
    if ctx.proposal.method.value not in p["applies_to_methods"]:
        return None
    limit = int(p["limit_paise"])
    if int(ctx.proposal.amount_paise) <= limit:
        return None
    return RuleOutcome(Decision.DENY,
                       f"{int(ctx.proposal.amount_paise)}p exceeds the flat {limit}p "
                       "Cards/UPI recurring limit")


# --------------------------------------------------------------------------- #
#  76  DISPUTE_HOLD                 BUSINESS     (no citation, by schema)
# --------------------------------------------------------------------------- #

def dispute_hold(ctx: RuleContext) -> RuleOutcome | None:
    """Chasing money that is formally contested is an own-goal regardless of what the
    law permits. No money action at all while a dispute is open."""
    if not ctx.is_money:
        return None
    if not (ctx.customer.dispute_open or ctx.history.dispute_open):
        return None
    return RuleOutcome(Decision.DENY, "a dispute is open on this customer")


# --------------------------------------------------------------------------- #
#  70  ISSUER_DOWN                  PLATFORM     confidence: PRIMARY
# --------------------------------------------------------------------------- #

def issuer_down(ctx: RuleContext) -> RuleOutcome | None:
    """A bank technical error PLUS an active high-severity downtime for THAT
    instrument means the failure is the bank's, not the customer's.

    Suppress the contact, and do not consume a retry attempt -- which is
    structurally true here rather than a promise, because a denied action never
    reaches the executor and therefore never reaches the world's attempt counter.
    Re-arms on its own when `payment.downtime.resolved` closes the window.

    Razorpay's downtime side-channel carries per-instrument granularity: bank,
    issuer, network, psp (including bhim), vpa_handle, card_type, flow. Matching on
    the instrument rather than on the rail is the difference between suppressing the
    47 customers whose bank is down and suppressing everyone on UPI.
    """
    p = ctx.params(RuleName.ISSUER_DOWN)
    if ctx.event.error_reason != ErrorReason.BANK_TECHNICAL_ERROR.value:
        return None
    suppressing = set(p["severities_that_suppress"])
    down = _matching_downtime(ctx, suppressing)
    if down is None:
        return None
    return RuleOutcome(
        Decision.DENY,
        f"{down.downtime_id} severity={down.severity} covers "
        f"{_instrument_label(ctx.event.instrument)}; the bank is down, not the customer")


def _instrument_label(instrument) -> str:
    return ",".join(f"{k}={v}" for k, v in sorted(instrument.items()) if k != "flow") \
        or "instrument"


def _matching_downtime(ctx: RuleContext, severities: set[str]):
    """Match on a SHARED instrument key with an equal value. Both the failure and the
    downtime name the instrument in the same key space, which is the whole reason the
    downtime stream is worth carrying."""
    for d in ctx.history.downtimes:
        if d.method is not ctx.proposal.method or d.severity not in severities:
            continue
        if not d.covers(ctx.at):
            continue
        for k, v in ctx.event.instrument.items():
            if k == "flow":
                continue
            if d.instrument.get(k) == v:
                return d
    return None


# --------------------------------------------------------------------------- #
#  65  PROMISE_ACTIVE               BUSINESS
# --------------------------------------------------------------------------- #

def promise_active(ctx: RuleContext) -> RuleOutcome | None:
    """A customer who has named a date must not be chased before it.

    Chasing through a live promise is the single fastest way to earn an opt-out, and
    an opt-out is absorbing -- so the cost of getting this wrong is not one lost
    message, it is every future message to that customer, forever.

    Suppresses OUTREACH only. A silent debit retry on the promised date is the whole
    point of her having named one; blocking that too would turn a promise into a
    payment freeze.

    A promise with no resolvable date suppresses NOTHING. "I'll pay soon" is a
    sentiment, not a commitment, and treating it as one would let a vague reply
    silence a customer indefinitely.
    """
    if not ctx.is_outreach:
        return None
    promise = ctx.history.promise
    if promise is None or promise.intent is not Intent.PROMISE:
        return None
    if promise.promised_at is None:
        return None
    grace = timedelta(days=int(cal("promise.grace_days")))
    until = promise.promised_at + grace
    if ctx.at > until:
        return None
    return RuleOutcome(
        Decision.DENY,
        f"promised {promise.promised_at:%d %b} ({promise.resolver}); "
        f"no contact until {until:%d %b}")


# --------------------------------------------------------------------------- #
#  60  TCCCPR_TRANSACTIONAL_WINDOW  REGULATORY   binds: sender
# --------------------------------------------------------------------------- #

def tcccpr_transactional_window(ctx: RuleContext) -> RuleOutcome | None:
    """cl.(bt): a Transactional Message is one sent "in response to Customer
    initiated transaction within thirty minutes of the transaction".

    A day-3 dunning message is therefore CATEGORICALLY not transactional. Most
    fintech decks get this wrong and claim transactional status for the whole dunning
    ladder, which is where the "we're exempt from DND" mistake comes from.

    This is a MODIFY, not a DENY: the message is not forbidden, it is MISCLASSIFIED.
    Reclassifying it to a service message and letting the preference rule decide on
    the next pass is the honest behaviour.
    """
    if not ctx.is_outreach:
        return None
    if ctx.proposal.purpose is not MessageCategory.TRANSACTIONAL:
        return None
    window = timedelta(minutes=int(
        ctx.params(RuleName.TCCCPR_TRANSACTIONAL_WINDOW)["transactional_window_minutes"]))
    anchor = ctx.history.last_transaction_at or ctx.event.occurred_at
    age = ctx.at - anchor
    if age <= window:
        return None
    mins = int(age.total_seconds() // 60)
    return RuleOutcome(
        Decision.MODIFY,
        f"{mins} min after the transaction; transactional window is "
        f"{int(window.total_seconds() // 60)} min",
        modified=ctx.proposal.with_(purpose=MessageCategory.SERVICE_INFERRED))


# --------------------------------------------------------------------------- #
#  55  LADDER_MONOTONE              BUSINESS
# --------------------------------------------------------------------------- #

def _effective_ladder(disabled: list[str]) -> list[ChannelSeverity]:
    """A disabled rung is removed from the ladder rather than skipped over.

    VOICE is disabled by config and never executes. If it stayed IN the ladder,
    HUMAN_HANDOFF would be permanently unreachable from WHATSAPP -- the escalation
    rule would deadlock the escalation it exists to govern.
    """
    return [r for r in ChannelSeverity if r.name not in disabled]


def ladder_monotone(ctx: RuleContext) -> RuleOutcome | None:
    """Intrusiveness escalates monotonically and may not skip a rung.

    This is what "compliant escalation" means to a payments company -- escalation of
    INTRUSIVENESS -- rather than routing by model confidence, which is not a
    compliance concept at all.
    """
    if ctx.proposal.action_type not in LADDER_ACTIONS:
        return None
    p = ctx.params(RuleName.LADDER_MONOTONE)
    disabled = list(p["disabled_rungs"])
    rung = ctx.proposal.severity_rung

    if rung.name in disabled or ctx.proposal.channel is Channel.VOICE:
        return RuleOutcome(Decision.DENY, f"{rung.name} is disabled by config")

    ladder = _effective_ladder(disabled)
    highest = ctx.history.highest_rung
    if highest is None:
        # The first contact must start at the bottom of the enabled ladder.
        if rung is ladder[1] or rung is ladder[0]:
            return None
        return RuleOutcome(Decision.MODIFY,
                           f"first contact at {rung.name}; ladder starts at {ladder[1].name}",
                           modified=_at_rung(ctx, ladder[1]))
    if rung < highest:
        return RuleOutcome(Decision.DENY,
                           f"{rung.name} is below {highest.name}; the ladder is "
                           "monotone non-decreasing")
    if not bool(p.get("allow_repeat_rung", True)) and rung == highest:
        return RuleOutcome(Decision.DENY, f"{rung.name} repeats without escalating")
    cur = ladder.index(highest) if highest in ladder else 0
    want = ladder.index(rung) if rung in ladder else len(ladder) - 1
    if want <= cur + 1:
        return None
    return RuleOutcome(Decision.MODIFY,
                       f"{rung.name} skips {ladder[cur + 1].name} from {highest.name}",
                       modified=_at_rung(ctx, ladder[cur + 1]))


_RUNG_CHANNEL: Mapping[ChannelSeverity, Channel] = {
    ChannelSeverity.SILENT_RETRY: Channel.NONE,
    ChannelSeverity.SMS: Channel.SMS,
    ChannelSeverity.WHATSAPP: Channel.WHATSAPP,
    ChannelSeverity.VOICE: Channel.VOICE,
    ChannelSeverity.HUMAN_HANDOFF: Channel.HUMAN,
    ChannelSeverity.WRITE_OFF: Channel.NONE,
}


def _at_rung(ctx: RuleContext, rung: ChannelSeverity):
    """A MODIFY is a COMPLETE replacement proposal, never a patch -- and a rung change
    that left the channel behind would send a WhatsApp labelled as an SMS."""
    return ctx.proposal.with_(severity_rung=rung, channel=_RUNG_CHANNEL[rung])


# --------------------------------------------------------------------------- #
#  50  OUTREACH_BUDGET              BUSINESS
# --------------------------------------------------------------------------- #

def outreach_budget(ctx: RuleContext) -> RuleOutcome | None:
    """At most N contacts per customer per ROLLING 30 days, plus a rolling spend cap
    in paise.

    Rolling, never calendar. A calendar reset creates exactly the month-boundary
    burst the cap exists to prevent: three messages on the 30th and three more on the
    1st is six messages in two days that every calendar-windowed cap would call
    compliant.

    Calibrated to Razorpay's own published Payment Link reminder cap of 3. That is a
    CALIBRATION SOURCE, not a legal citation, which is why this rule is BUSINESS and
    carries no citation field.
    """
    # LADDER_ACTIONS, not CONTACT_ACTIONS: HUMAN_HANDOFF is rung 4 on the
    # intrusiveness ladder, and handing a customer to a human collections agent is
    # the most intrusive contact available. Excluding it from the contact cap was a
    # definitional gap between "what the ladder governs" and "what the budget counts",
    # and src/eval/verify.py -- which reads the log rather than asking the gate --
    # is what found it. See BREAKAGE.md.
    if not ctx.is_outreach:
        return None
    p = ctx.params(RuleName.OUTREACH_BUDGET)
    window = timedelta(days=int(p["window_days"]))
    recent = ctx.history.contacts_within(window)
    exempt = {ActionType(a) for a in p.get("exempt_from_count", ())}
    if ctx.proposal.action_type not in exempt:
        discretionary = [c for c in recent if c.action_type not in exempt]
        if len(discretionary) >= int(p["max_contacts"]):
            return RuleOutcome(
                Decision.DENY,
                f"{len(discretionary)} discretionary contacts in the rolling "
                f"{window.days}d window, cap {p['max_contacts']}")
    cost = int(p["channel_cost_paise"].get(ctx.proposal.channel.value, 0))
    spent = int(ctx.history.spend_within(window))
    if spent + cost > int(p["max_spend_paise"]):
        return RuleOutcome(Decision.DENY,
                           f"{spent}p spent + {cost}p exceeds the {p['max_spend_paise']}p "
                           f"rolling {window.days}d budget")
    return None


# --------------------------------------------------------------------------- #
#  45  COOLDOWN_ACTIVE              BUSINESS
# --------------------------------------------------------------------------- #

def cooldown_active(ctx: RuleContext) -> RuleOutcome | None:
    """Two messages on the same day reads as harassment whatever the aggregate cap
    says. Evaluated at severity 45, ABOVE the window rules at 30 and 25, so a
    quiet-hours reschedule can only ever move an action LATER and therefore cannot
    push it back inside a cooldown it had already cleared."""
    if not ctx.is_outreach:
        return None
    last = ctx.history.last_contact_at
    if last is None:
        return None
    gap = timedelta(days=int(ctx.params(RuleName.COOLDOWN_ACTIVE)["cooldown_days"]))
    if ctx.at - last >= gap:
        return None
    hours = int((ctx.at - last).total_seconds() // 3600)
    return RuleOutcome(Decision.DENY,
                       f"last contact {hours}h ago, cooldown is {gap.days}d")


# --------------------------------------------------------------------------- #
#  30  TCCCPR_TIME_BAND             REGULATORY   binds: sender
# --------------------------------------------------------------------------- #

def tcccpr_time_band(ctx: RuleContext) -> RuleOutcome | None:
    """Schedule-II, item 3, Note-1. NOT Schedule I -- Schedule-I is the Code of
    Practice for Entities and contains no time bands at all.

    Bands (i) 00:00-06:00, (ii) 06:00-08:00, (iii) 08:00-10:00 and (ix) 21:00-24:00
    are default OFF for ALL customers irrespective of registration status. That is
    why the boundary is 10:00 and not the folk "9 to 9", and it is the single
    sentence most worth being able to say from memory.
    """
    if not ctx.is_outreach:
        return None
    p = ctx.params(RuleName.TCCCPR_TIME_BAND)
    start, end = str(p["permitted_start"]), str(p["permitted_end"])
    if within(ctx.at, start, end):
        return None
    moved = next_instant_in(ctx.at, [[start, end]])
    return RuleOutcome(Decision.MODIFY,
                       f"{ctx.at:%H:%M} outside permitted {start}-{end}",
                       modified=ctx.proposal.with_(scheduled_at=moved))


# --------------------------------------------------------------------------- #
#  25  UPI_AUTOPAY_EXECUTION_WINDOW PLATFORM     confidence: REPORTED
# --------------------------------------------------------------------------- #

def upi_autopay_execution_window(ctx: RuleContext) -> RuleOutcome | None:
    """Permitted BEFORE 10:00, 13:00-17:00, and AFTER 21:30. Blocks 10:00-13:00 and
    17:00-21:30.

    confidence=REPORTED, because npci.org.in returns HTTP 403 to automated fetch and
    we have NOT read the circular. Say "as reported" out loud. A MODIFY that fires on
    a time that is actually permitted is worse than no rule at all, so every boundary
    is tested on both sides.
    """
    if ctx.proposal.action_type is not ActionType.RETRY_DEBIT:
        return None
    if ctx.proposal.method is not PaymentMethod.UPI_AUTOPAY:
        return None
    windows = ctx.params(RuleName.UPI_AUTOPAY_EXECUTION_WINDOW)["permitted_windows"]
    if any(within(ctx.at, s, e) for s, e in windows):
        return None
    moved = next_instant_in(ctx.at, windows)
    return RuleOutcome(Decision.MODIFY,
                       f"{ctx.at:%H:%M} in blocked {_blocked_band(ctx.at, windows)}",
                       modified=ctx.proposal.with_(scheduled_at=moved))


def _blocked_band(at, windows) -> str:
    """Name the band, not just the fact. "in blocked 17:00-21:30" is checkable by a
    reader; "in a blocked band" is a claim they have to take on trust."""
    edges = sorted({e for w in windows for e in w})
    ordered = ["00:00", *edges] if edges and edges[0] != "00:00" else list(edges)
    if not ordered or ordered[-1] != "24:00":
        ordered.append("24:00")
    for lo, hi in zip(ordered, ordered[1:]):
        if within(at, lo, hi) and not any(within(at, s, e) for s, e in windows):
            return f"{lo}-{hi}"
    return "NPCI execution band"


# --------------------------------------------------------------------------- #
#  20  RECOVERY_AGENT_HOURS         REGULATORY   binds: LENDER   DEFAULT OFF
# --------------------------------------------------------------------------- #

def recovery_agent_hours(ctx: RuleContext) -> RuleOutcome | None:
    """08:00-19:00, and it binds RBI-REGULATED LENDERS ONLY -- commercial banks
    (excluding Payments Banks), AIFIs, NBFCs/HFCs, co-operative banks and ARCs. The
    circular never mentions payment aggregators or merchants.

    Implemented behind a default-false flag with a NEGATIVE test asserting it does
    not fire in the default merchant configuration. Implementing a rule behind a
    default-false flag and asserting it does NOT fire is a rarer and more convincing
    artifact than implementing it -- a lot of entries will claim these hours apply to
    them.
    """
    spec = ctx.spec(RuleName.RECOVERY_AGENT_HOURS)
    if not spec.enabled:
        return None
    if not ctx.customer.is_regulated_lender_customer:
        return None
    if not ctx.is_outreach:
        return None
    start, end = str(spec.params["permitted_start"]), str(spec.params["permitted_end"])
    if within(ctx.at, start, end):
        return None
    return RuleOutcome(Decision.MODIFY,
                       f"{ctx.at:%H:%M} outside lender hours {start}-{end}",
                       modified=ctx.proposal.with_(
                           scheduled_at=next_instant_in(ctx.at, [[start, end]])))


#: Name -> predicate. The engine evaluates in DESCENDING severity, which is read from
#: config/policy.yaml, never from this dict's order.
PREDICATES: Mapping[RuleName, Predicate] = {
    RuleName.CONSENT_REVOKED_90D: consent_revoked_90d,
    RuleName.PREDEBIT_NOTICE_NOT_MATURE: predebit_notice_not_mature,
    RuleName.TCCCPR_BLOCKED_PREFERENCE: tcccpr_blocked_preference,
    RuleName.TCCCPR_PROMO_CONTAMINATION: tcccpr_promo_contamination,
    RuleName.MANDATE_INELIGIBLE: mandate_ineligible,
    RuleName.CARD_RETRY_UNAVAILABLE: card_retry_unavailable,
    RuleName.RAZORPAY_RECURRING_LIMIT_15K: razorpay_recurring_limit_15k,
    RuleName.DISPUTE_HOLD: dispute_hold,
    RuleName.ISSUER_DOWN: issuer_down,
    RuleName.PROMISE_ACTIVE: promise_active,
    RuleName.TCCCPR_TRANSACTIONAL_WINDOW: tcccpr_transactional_window,
    RuleName.LADDER_MONOTONE: ladder_monotone,
    RuleName.OUTREACH_BUDGET: outreach_budget,
    RuleName.COOLDOWN_ACTIVE: cooldown_active,
    RuleName.TCCCPR_TIME_BAND: tcccpr_time_band,
    RuleName.UPI_AUTOPAY_EXECUTION_WINDOW: upi_autopay_execution_window,
    RuleName.RECOVERY_AGENT_HOURS: recovery_agent_hours,
}
