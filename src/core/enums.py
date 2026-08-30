"""Closed enums. Zero internal dependencies.

Every enum here is CLOSED: adding a member is a deliberate schema change that
must be reflected in config/ and in docs/REGULATIONS.md. Nothing in this module
may import anything else from this repo.
"""

from __future__ import annotations

from enum import Enum, IntEnum, unique


@unique
class Arm(str, Enum):
    """The five measurement arms. See docs/DECISIONS.md."""

    A = "A"              # no intervention -- organic recovery, the counterfactual
    B = "B"              # Razorpay's documented native behaviour, per rail
    B_PRIME = "B_PRIME"  # Razorpay cadence spending Arm C's realised contact budget
    C = "C"              # the system: tier0 -> proposal -> policy gate -> executor
    D = "D"              # identical to C but with NullPolicy -- the price of the gate


@unique
class Surface(str, Enum):
    """The revenue-at-risk surfaces named in the track brief."""

    PAYMENT_FAILURE = "PAYMENT_FAILURE"
    MANDATE_DEBIT_FAILURE = "MANDATE_DEBIT_FAILURE"
    SUBSCRIPTION_RENEWAL_FAILURE = "SUBSCRIPTION_RENEWAL_FAILURE"
    INVOICE_OVERDUE = "INVOICE_OVERDUE"
    CHECKOUT_ABANDONMENT = "CHECKOUT_ABANDONMENT"


@unique
class PaymentMethod(str, Enum):
    """The rails. Arm B behaves DIFFERENTLY on each -- see src/harness/arms.py."""

    UPI_AUTOPAY = "upi_autopay"
    CARD_SUBSCRIPTION = "card_subscription"
    EMANDATE = "emandate"
    PAYMENT_LINK = "payment_link"


@unique
class MandateState(str, Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    NOT_ACTIVE = "not_active"
    NONE = "none"          # one-off payment link: no mandate exists


@unique
class Decision(str, Enum):
    ALLOW = "ALLOW"
    MODIFY = "MODIFY"
    DENY = "DENY"


@unique
class RuleBasis(str, Enum):
    """Provenance. The distinction is the whole credibility argument.

    REGULATORY -- encodes a real instrument; requires citation + effective_date + binds.
    PLATFORM   -- encodes documented vendor behaviour; requires a URL + confidence.
    BUSINESS   -- our own default; MUST NOT carry a citation, MUST carry a rationale.
    """

    REGULATORY = "REGULATORY"
    PLATFORM = "PLATFORM"
    BUSINESS = "BUSINESS"


@unique
class Confidence(str, Enum):
    PRIMARY = "PRIMARY"    # we read the primary source
    REPORTED = "REPORTED"  # corroborated only by secondary reporting -- say "as reported"


@unique
class Binds(str, Enum):
    """Who a regulatory instrument actually binds. Misattributing this is the
    exact failure mode docs/REGULATIONS-SOURCE.md exists to prevent."""

    ISSUER = "issuer"
    ACQUIRER = "acquirer"
    MERCHANT = "merchant"
    SENDER = "sender"
    LENDER = "lender"
    NONE = "none"          # BUSINESS rules bind nobody in law


@unique
class MessageCategory(str, Enum):
    """TCCCPR 2018 content classes. TRANSACTIONAL is only within 30 minutes of a
    customer-initiated transaction (cl.(bt)) -- a day-3 dunning message is not one."""

    TRANSACTIONAL = "TRANSACTIONAL"
    SERVICE_INFERRED = "SERVICE_INFERRED"    # rests on inferred consent; EM para 39
    SERVICE_EXPLICIT = "SERVICE_EXPLICIT"    # needs explicit consent
    PROMOTIONAL = "PROMOTIONAL"


@unique
class ConsentBasis(str, Enum):
    INFERRED = "INFERRED"    # DPDP s.7(a); subsists for the duration of the contract
    EXPLICIT = "EXPLICIT"
    REVOKED = "REVOKED"      # 90-day re-acquisition bar applies
    NONE = "NONE"


@unique
class ContractStatus(str, Enum):
    """Inferred consent subsists only while the contract subsists."""

    SUBSISTING = "SUBSISTING"
    DISCHARGED = "DISCHARGED"


@unique
class PreferenceStatus(str, Enum):
    """NCPR / DND registration. Post-Feb-2025 FULLY_BLOCKED blocks promotional and
    explicit-consent service messages -- NOT service-under-inferred-consent."""

    UNREGISTERED = "UNREGISTERED"
    PARTIALLY_BLOCKED = "PARTIALLY_BLOCKED"
    FULLY_BLOCKED = "FULLY_BLOCKED"


class ChannelSeverity(IntEnum):
    """ORDERED intrusiveness ladder. 'Compliant escalation' means escalating
    intrusiveness monotonically -- not routing by model confidence.

    Comparison is the point: LADDER_MONOTONE gates every rung transition.
    """

    SILENT_RETRY = 0
    SMS = 1
    WHATSAPP = 2
    VOICE = 3          # present in the enum, DISABLED in config. Never executes.
    HUMAN_HANDOFF = 4
    WRITE_OFF = 5


@unique
class Channel(str, Enum):
    NONE = "none"      # money actions have no contact channel
    SMS = "sms"
    WHATSAPP = "whatsapp"
    VOICE = "voice"
    EMAIL = "email"
    HUMAN = "human"


@unique
class ActionType(str, Enum):
    NO_ACTION = "NO_ACTION"
    RETRY_DEBIT = "RETRY_DEBIT"
    SEND_PRE_DEBIT_NOTICE = "SEND_PRE_DEBIT_NOTICE"
    SEND_MESSAGE = "SEND_MESSAGE"
    SEND_PAYMENT_LINK = "SEND_PAYMENT_LINK"
    SEND_REAUTH_LINK = "SEND_REAUTH_LINK"
    HUMAN_HANDOFF = "HUMAN_HANDOFF"
    WRITE_OFF = "WRITE_OFF"


#: Which ActionTypes move money. A DISPUTE_HOLD stops these and only these.
MONEY_ACTIONS: frozenset[ActionType] = frozenset(
    {ActionType.RETRY_DEBIT, ActionType.SEND_PAYMENT_LINK}
)

#: Which ActionTypes put a message in front of a human. Contact caps apply to these.
CONTACT_ACTIONS: frozenset[ActionType] = frozenset(
    {
        ActionType.SEND_PRE_DEBIT_NOTICE,
        ActionType.SEND_MESSAGE,
        ActionType.SEND_PAYMENT_LINK,
        ActionType.SEND_REAUTH_LINK,
    }
)


@unique
class ErrorSource(str, Enum):
    """Razorpay `error_source`. NOTE: the classifier must TOLERATE out-of-enum
    values -- Razorpay's own netbanking payment.failed sample carries
    error_source "bank", which is not in the documented netbanking source list."""

    CUSTOMER = "customer"
    BUSINESS = "business"
    BANK = "bank"
    ISSUER_BANK = "issuer_bank"
    GATEWAY = "gateway"
    NBFC = "nbfc"
    RAZORPAY = "razorpay"
    UNKNOWN = "unknown"


@unique
class ErrorStep(str, Enum):
    PAYMENT_INITIATION = "payment_initiation"
    PAYMENT_AUTHENTICATION = "payment_authentication"
    PAYMENT_AUTHORIZATION = "payment_authorization"
    PAYMENT_DEBIT_RESPONSE = "payment_debit_response"
    UNKNOWN = "unknown"


@unique
class ErrorReason(str, Enum):
    """Razorpay `error_reason` values we key Tier 0 on.

    The four AMBIGUOUS ones are vendor-defined, not chosen by us: Razorpay
    documents for payment_failed and card_declined that it "may not have access
    to specific details regarding the failure reason". `server_error` is NOT in
    that bucket -- it is documented as "Technical error at Razorpay's server",
    which is diagnostic.
    """

    INSUFFICIENT_FUNDS = "insufficient_funds"
    MANDATE_EXPIRED = "mandate_expired"
    MANDATE_CANCELLED = "mandate_cancelled"
    MANDATE_NOT_ACTIVE = "mandate_not_active"
    MANDATE_PAUSED = "mandate_paused"
    DEBIT_INSTRUMENT_BLOCKED = "debit_instrument_blocked"
    TRANSACTION_LIMIT_EXCEEDED = "transaction_limit_exceeded"
    BANK_TECHNICAL_ERROR = "bank_technical_error"
    SERVER_ERROR = "server_error"
    # -- the documented AMBIGUOUS bucket: four, not five --
    PAYMENT_FAILED = "payment_failed"
    CARD_DECLINED = "card_declined"
    PAYMENT_DECLINED = "payment_declined"
    PAYMENT_CANCELLED = "payment_cancelled"


#: Razorpay's own documented catch-alls. Tier 0 must escalate, never guess.
AMBIGUOUS_REASONS: frozenset[ErrorReason] = frozenset(
    {
        ErrorReason.PAYMENT_FAILED,
        ErrorReason.CARD_DECLINED,
        ErrorReason.PAYMENT_DECLINED,
        ErrorReason.PAYMENT_CANCELLED,
    }
)


@unique
class FailureReason(str, Enum):
    """Tier-0 OUTPUT: the classified reason. Distinct from the raw ErrorReason."""

    INSUFFICIENT_FUNDS = "INSUFFICIENT_FUNDS"
    MANDATE_DEAD = "MANDATE_DEAD"            # expired/cancelled/not_active -> never retry
    MANDATE_PAUSED = "MANDATE_PAUSED"        # recoverable: ask customer to resume
    INSTRUMENT_BLOCKED = "INSTRUMENT_BLOCKED"
    LIMIT_EXCEEDED = "LIMIT_EXCEEDED"
    ISSUER_DOWN = "ISSUER_DOWN"              # suppress contact, do NOT consume an attempt
    PLATFORM_ERROR = "PLATFORM_ERROR"
    AMBIGUOUS = "AMBIGUOUS"                  # escalate; M7 is a stub -> HUMAN_HANDOFF


@unique
class RuleName(str, Enum):
    """The policy rules. severity lives in config/policy.yaml, never here."""

    CONSENT_REVOKED_90D = "CONSENT_REVOKED_90D"
    PREDEBIT_NOTICE_NOT_MATURE = "PREDEBIT_NOTICE_NOT_MATURE"
    TCCCPR_BLOCKED_PREFERENCE = "TCCCPR_BLOCKED_PREFERENCE"
    TCCCPR_PROMO_CONTAMINATION = "TCCCPR_PROMO_CONTAMINATION"
    MANDATE_INELIGIBLE = "MANDATE_INELIGIBLE"
    CARD_RETRY_UNAVAILABLE = "CARD_RETRY_UNAVAILABLE"
    RAZORPAY_RECURRING_LIMIT_15K = "RAZORPAY_RECURRING_LIMIT_15K"
    DISPUTE_HOLD = "DISPUTE_HOLD"
    ISSUER_DOWN = "ISSUER_DOWN"
    PROMISE_ACTIVE = "PROMISE_ACTIVE"
    TCCCPR_TRANSACTIONAL_WINDOW = "TCCCPR_TRANSACTIONAL_WINDOW"
    LADDER_MONOTONE = "LADDER_MONOTONE"
    OUTREACH_BUDGET = "OUTREACH_BUDGET"
    COOLDOWN_ACTIVE = "COOLDOWN_ACTIVE"
    TCCCPR_TIME_BAND = "TCCCPR_TIME_BAND"
    UPI_AUTOPAY_EXECUTION_WINDOW = "UPI_AUTOPAY_EXECUTION_WINDOW"
    RECOVERY_AGENT_HOURS = "RECOVERY_AGENT_HOURS"


@unique
class Intent(str, Enum):
    """Reply-understanding output (M8B, Session 7)."""

    PROMISE = "PROMISE"
    REFUSAL = "REFUSAL"
    DISPUTE = "DISPUTE"
    OPT_OUT = "OPT_OUT"
    UNCLEAR = "UNCLEAR"


@unique
class Outcome(str, Enum):
    """What actually happened to an executed action, per the world."""

    PENDING = "PENDING"
    RECOVERED = "RECOVERED"
    FAILED = "FAILED"
    NO_OP_DUPLICATE = "NO_OP_DUPLICATE"
    REFUSED_BY_POLICY = "REFUSED_BY_POLICY"
    SUPPRESSED = "SUPPRESSED"
    OPTED_OUT = "OPTED_OUT"


@unique
class RecordType(str, Enum):
    """One audit record per stage. audit.jsonl is the ONLY state."""

    EVENT_OBSERVED = "EVENT_OBSERVED"
    PROPOSAL = "PROPOSAL"
    VERDICT = "VERDICT"
    EXECUTION = "EXECUTION"
    OUTCOME = "OUTCOME"
    REFUSAL = "REFUSAL"
    CRASH_MARKER = "CRASH_MARKER"
