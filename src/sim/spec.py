"""The world, generated once per seed and frozen.

Ground truth is drawn HERE, from the world seed alone, and is therefore identical
across every arm. That is what makes the per-seed deltas a PAIRED comparison: Arm A
and Arm C face the same customer, with the same true failure cause, on the same day,
who would have self-healed on the same day had nobody touched them.

Action OUTCOMES are not drawn here. They are drawn at run time from an RNG seeded on
(run_id, arm, event_id), because an action taken only in Arm C must not consume a
draw that Arm A would otherwise have seen.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Mapping, Sequence

from src.core.config import cal, load_yaml
from src.core.enums import (
    ConsentBasis,
    ContractStatus,
    ErrorReason,
    FailureReason,
    MandateState,
    PaymentMethod,
    PreferenceStatus,
    Surface,
)
from src.core.types import (
    IST,
    Customer,
    CustomerId,
    DowntimeWindow,
    EventId,
    FailureEvent,
    Money,
)
from src.sim.envelopes import (
    MANDATE_DEAD_REASONS,
    OUT_OF_ENUM_SOURCE,
    REASON_ENVELOPE,
)
from src.sim.truth import CaseTruth

# Names are cosmetic: they appear in the frame, never in a decision.
_FIRST = ("Priya", "Rahul", "Ananya", "Vikram", "Meera", "Arjun", "Kavya", "Rohan",
          "Divya", "Aditya", "Sneha", "Karthik", "Neha", "Sanjay", "Ishita", "Farhan",
          "Anjali", "Nikhil", "Pooja", "Harsh")
_LAST = ("Sharma", "Iyer", "Patel", "Reddy", "Nair", "Gupta", "Bose", "Khanna",
         "Menon", "Joshi", "Rao", "Sinha")
_MERCHANTS = ("Vaayu Fitness", "Kadak Coffee Club", "Tarang Music", "Prayog Labs",
              "Neelam Grocers", "Setu Learning", "Aarambh Health", "Dhaara Water")
_ISSUERS = ("SBIN", "HDFC", "ICIC", "UTIB", "KKBK", "PUNB", "BARB", "YESB")

_INSTRUMENT_KEY: Mapping[PaymentMethod, str] = {
    PaymentMethod.UPI_AUTOPAY: "psp",
    PaymentMethod.CARD_SUBSCRIPTION: "issuer",
    PaymentMethod.EMANDATE: "bank",
    PaymentMethod.PAYMENT_LINK: "bank",
}

# Romanised Hinglish, drawn by INTENT and then flavoured by reason.
#
# The intent pool is what a replying customer actually says, and it is independent of
# why the payment failed: someone told their mandate is dead still replies "kal kar
# dunga". Keying replies only on the reason -- which this did until Session 7 -- meant
# no reply in a whole run ever parsed as a promise, so PROMISE_ACTIVE had unit tests
# and no path to firing. See BREAKAGE.md.
#: The offset each PROMISE phrase means, in days. Ground truth: the agent must
#: recover this from the text, and the world never tells it.
PROMISE_OFFSETS: Mapping[str, int] = {
    "kal kar dunga pakka": 1,
    "parso pay kar dunga": 2,
    "do din mein kar deta hoon": 2,
    "agle hafte kar dunga": 7,
    "5 din mein kar dunga": 5,
}

_BY_INTENT: Mapping[str, tuple[str, ...]] = {
    # RELATIVE phrases only, each paired below with the offset the customer MEANT.
    # Absolute phrases ("3 tarikh", "salary ke baad") are deliberately absent: the
    # world would have to resolve them against the message date to know what it meant,
    # and that is the parser's job. The world reproducing the parser would make the
    # end-to-end agreement between them circular. Those phrases are exercised in
    # tests/unit/test_parse.py, where the message date is explicit.
    "PROMISE": tuple(t for t, _ in (
        ("kal kar dunga pakka", 1),
        ("parso pay kar dunga", 2),
        ("do din mein kar deta hoon", 2),
        ("agle hafte kar dunga", 7),
        ("5 din mein kar dunga", 5),
    )),
    "REFUSAL": (
        "subscription cancel kar do",
        "mujhe ab nahi chahiye",
        "nahi karunga, band kar do",
    ),
    "DISPUTE": (
        "maine to kar diya tha, paisa kat gaya",
        "ye charge galat hai",
        "double charge ho gaya, refund karo",
    ),
    "OPT_OUT": (
        "STOP. mujhe message mat bhejo",
        "message band karo, pareshan mat karo",
    ),
}

#: Reason-flavoured, informational replies. These are the UNCLEAR bucket.
_REPLIES: Mapping[FailureReason, tuple[str, ...]] = {
    FailureReason.INSUFFICIENT_FUNDS: (
        "salary aane ke baad kar dunga, 3 tarikh tak",
        "abhi balance nahi hai bhai, agle hafte",
        "kal kar dunga pakka",
    ),
    FailureReason.MANDATE_PAUSED: (
        "mandate pause kiya tha, ab resume kar diya hai",
        "maine app se pause kiya tha. dobara try karo",
    ),
    FailureReason.MANDATE_DEAD: (
        "card expire ho gaya hai, naya add karna padega",
        "wo account band ho gaya",
    ),
    FailureReason.INSTRUMENT_BLOCKED: ("bank ne block kar diya hai",),
    FailureReason.LIMIT_EXCEEDED: ("limit cross ho gayi, link bhej do",),
    FailureReason.ISSUER_DOWN: ("bank ka server down tha, ab try karo",),
    FailureReason.PLATFORM_ERROR: ("kuch error aa raha tha, phir se bhejo",),
}
_OPT_OUT_REPLY = "STOP. mujhe message mat bhejo"


@dataclass(frozen=True, slots=True)
class Case:
    """One revenue-at-risk event and the truth behind it, side by side.

    The pairing is deliberate and is why this type lives in `src/sim`: nothing that
    can reach the agent may hold a `CaseTruth`.
    """

    day: int                 # logical day the failure occurs, 0..horizon
    event: FailureEvent      # what the agent sees
    truth: CaseTruth         # what is actually true

    @property
    def method(self) -> PaymentMethod:
        return self.event.method

    @property
    def customer_id(self) -> CustomerId:
        return self.event.customer_id

    @property
    def event_id(self) -> EventId:
        return self.event.event_id


@dataclass(frozen=True, slots=True)
class WorldSpec:
    seed: int
    start: datetime
    horizon_days: int
    customers: Mapping[CustomerId, Customer]
    cases: tuple[Case, ...]
    downtimes: tuple[DowntimeWindow, ...]
    case_open_days: int
    _by_day_cache: dict | None = None      # built on first use; not part of the world

    def cases_on(self, day: int) -> tuple[Case, ...]:
        return self._by_day.get(day, ())

    @property
    def _by_day(self) -> dict[int, tuple[Case, ...]]:
        cached = getattr(self, "_by_day_cache", None)
        if cached is None:
            acc: dict[int, list[Case]] = {}
            for c in self.cases:
                acc.setdefault(c.day, []).append(c)
            cached = {k: tuple(v) for k, v in acc.items()}
            object.__setattr__(self, "_by_day_cache", cached)
        return cached


# --------------------------------------------------------------------------- #
# sampling helpers -- all take the injected Random, none read a clock
# --------------------------------------------------------------------------- #


def _pick(rng: random.Random, weights: Mapping[str, float]) -> str:
    keys = sorted(weights)                     # sorted => order-independent draw
    total = sum(weights[k] for k in keys)
    x = rng.random() * total
    acc = 0.0
    for k in keys:
        acc += weights[k]
        if x < acc:
            return k
    return keys[-1]


def _poisson(rng: random.Random, lam: float) -> int:
    """Knuth. Fine for the small lambda we use and it keeps the draw on the
    injected Random rather than reaching for numpy's global state."""
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def _weibull_day(rng: random.Random, shape: float, window: int) -> int:
    """Day of recovery inside `window`, front-loaded for shape > 1."""
    u = rng.random()
    frac = (-math.log(1.0 - u * 0.999)) ** (1.0 / shape) / (math.log(1000.0) ** (1.0 / shape))
    return max(0, min(window - 1, int(frac * window)))


# --------------------------------------------------------------------------- #
# the generator
# --------------------------------------------------------------------------- #


def generate(seed: int, rng: random.Random) -> WorldSpec:
    sim = load_yaml("simulator.yaml")
    start = datetime.fromisoformat(sim["start_date"]).replace(tzinfo=IST)
    horizon = int(sim["horizon_days"])
    population = int(sim["population"])

    customers: dict[CustomerId, Customer] = {}
    cust_method: dict[CustomerId, PaymentMethod] = {}
    cust_issuer: dict[CustomerId, str] = {}

    for i in range(population):
        cid = CustomerId(f"cust_{1000 + i}")
        basis = ConsentBasis(_pick(rng, sim["customer"]["consent_basis"]))
        customers[cid] = Customer(
            customer_id=cid,
            name=f"{rng.choice(_FIRST)} {rng.choice(_LAST)}",
            consent_basis=basis,
            preference_status=PreferenceStatus(_pick(rng, sim["customer"]["preference_status"])),
            contract_status=(
                ContractStatus.DISCHARGED
                if rng.random() < sim["customer"]["contract_discharged_share"]
                else ContractStatus.SUBSISTING
            ),
            is_regulated_lender_customer=(
                rng.random() < sim["customer"]["regulated_lender_customer_share"]
            ),
            consent_revoked_at=(
                start - timedelta(days=rng.randint(1, 200))
                if basis is ConsentBasis.REVOKED else None
            ),
            dispute_open=rng.random() < sim["customer"]["dispute_open_share"],
        )
        cust_method[cid] = PaymentMethod(_pick(rng, sim["method_mix"]))
        cust_issuer[cid] = rng.choice(_ISSUERS)

    # Downtimes FIRST: an ISSUER_DOWN failure is CAUSED by an outage, so the outage
    # has to exist before the failure can be placed inside it. Generating the two
    # independently -- which is what this did until Session 4 -- means they never
    # coincide, the suppression rule never fires, and its test passes vacuously.
    downtimes = _generate_downtimes(rng, sim, start, horizon)
    cases = _generate_cases(seed, rng, sim, start, horizon, customers, cust_method,
                            cust_issuer, downtimes)

    return WorldSpec(
        seed=seed, start=start, horizon_days=horizon, customers=customers,
        cases=tuple(cases), downtimes=tuple(downtimes),
        case_open_days=int(sim["case_open_days"]),
    )


def _generate_cases(
    seed: int, rng: random.Random, sim: Mapping, start: datetime, horizon: int,
    customers: Mapping[CustomerId, Customer],
    cust_method: Mapping[CustomerId, PaymentMethod],
    cust_issuer: Mapping[CustomerId, str],
    downtimes: Sequence[DowntimeWindow],
) -> list[Case]:
    lam = float(cal("failure_arrival.events_per_customer_horizon"))
    reason_mix = load_yaml("calibration.yaml")["failure_reason_mix"]
    ambiguous_share = float(sim["ambiguous_reason_share"])
    oo_enum_share = float(cal("envelope.out_of_enum_error_source_share"))
    notif_share = float(sim["notification_object_share"]["upi_autopay"])
    link_invoice_share = float(sim["payment_link_invoice_share"])
    surface_by_method = sim["surface_by_method"]

    base_rate = float(cal("organic_recovery.base_rate_30d"))
    shape = float(cal("organic_recovery.daily_hazard_shape"))
    org_window = int(cal("organic_recovery_shape.window_days"))
    org_mult = cal("organic_recovery_shape.reason_multiplier")
    opt_out_rate = float(cal("reply.opt_out_rate_per_contact"))
    reply_rate = float(cal("reply.reply_rate"))
    intent_mix = cal("reply_intent.intent_mix")
    promise_kept_rate = float(cal("reply.promise_kept_rate"))
    payday_day = int(cal("payday.day_of_month"))
    payday_window = int(cal("payday.window_days"))

    amt = sim["amount_paise"]
    mu = math.log(float(amt["median_paise"]))

    cases: list[Case] = []
    n = 0
    for cid in sorted(customers):
        method = cust_method[cid]
        for _ in range(_poisson(rng, lam)):
            day = rng.randrange(0, horizon)
            occurred = (start + timedelta(days=day)).replace(hour=rng.randrange(6, 22),
                                                             minute=rng.randrange(0, 60))
            n += 1
            eid = EventId(f"evt_{10000 + n}")

            rupees_val = int(round(rng.lognormvariate(mu, float(amt["sigma"])) / 100.0))
            paise = Money(max(int(amt["min_paise"]),
                              min(int(amt["max_paise"]), rupees_val * 100)))

            reason = FailureReason(_pick(rng, reason_mix[method.value]["value"]))

            # An outage failure is placed INSIDE an open window for its own rail, and
            # inherits that window's instrument. Otherwise the downtime side-channel
            # correlates with nothing and ISSUER_DOWN can never fire.
            issuer = cust_issuer[cid]
            if reason is FailureReason.ISSUER_DOWN:
                candidates = [d for d in downtimes if d.method is method]
                if candidates:
                    d = candidates[rng.randrange(len(candidates))]
                    span = ((d.resolved_at or d.started_at) - d.started_at).total_seconds()
                    occurred = d.started_at + timedelta(seconds=rng.random() * max(span, 60))
                    day = (occurred.date() - start.date()).days
                    if not 0 <= day < horizon:
                        occurred = d.started_at
                        day = max(0, min(horizon - 1,
                                         (occurred.date() - start.date()).days))
                    issuer = next((v for k, v in d.instrument.items() if k != "flow"),
                                  issuer)
                else:
                    reason = FailureReason.PLATFORM_ERROR

            err_reason, err_source, err_step, err_code, err_desc = REASON_ENVELOPE[reason]

            # Razorpay's four documented catch-alls. Emitted INSTEAD of the specific
            # code at the pre-registered rate, so Tier-0 coverage is measured, not dialled.
            if rng.random() < ambiguous_share:
                err_reason = sorted(
                    r.value for r in (
                        ErrorReason.PAYMENT_FAILED, ErrorReason.CARD_DECLINED,
                        ErrorReason.PAYMENT_DECLINED, ErrorReason.PAYMENT_CANCELLED,
                    )
                )[rng.randrange(4)]
                err_desc = "The payment failed. Please try again."

            # Razorpay's own netbanking sample carries an out-of-enum error_source.
            if method in (PaymentMethod.EMANDATE, PaymentMethod.PAYMENT_LINK) \
                    and rng.random() < oo_enum_share:
                err_source = OUT_OF_ENUM_SOURCE

            mandate_state = MandateState.NONE
            if method is not PaymentMethod.PAYMENT_LINK:
                mandate_state = (
                    MandateState.EXPIRED if err_reason in MANDATE_DEAD_REASONS
                    else MandateState.PAUSED if reason is FailureReason.MANDATE_PAUSED
                    else MandateState.ACTIVE
                )

            is_invoice = method is PaymentMethod.PAYMENT_LINK and rng.random() < link_invoice_share
            surface = (
                Surface(surface_by_method[method.value]) if method is not PaymentMethod.PAYMENT_LINK
                else (Surface.INVOICE_OVERDUE if is_invoice else Surface.PAYMENT_FAILURE)
            )

            event = FailureEvent(
                event_id=eid, surface=surface, customer_id=cid, occurred_at=occurred,
                amount_paise=paise, method=method,
                payment_id=f"pay_{eid[4:]}", order_id=f"order_{eid[4:]}",
                subscription_id=(f"sub_{80000 + n}"
                                 if method is not PaymentMethod.PAYMENT_LINK else None),
                invoice_id=f"inv_{60000 + n}" if is_invoice else None,
                error_code=err_code, error_description=err_desc, error_source=err_source,
                error_step=err_step, error_reason=err_reason,
                # The PLATFORM's counter, read off the entity. 1 at first failure on the
                # card-subscription ladder; the other rails do not run one.
                auth_attempts=1 if method is PaymentMethod.CARD_SUBSCRIPTION else 0,
                charge_at=occurred, mandate_state=mandate_state,
                notification_object_present=(method is PaymentMethod.UPI_AUTOPAY
                                             and rng.random() < notif_share),
                merchant_name=_MERCHANTS[n % len(_MERCHANTS)],
                instrument={_INSTRUMENT_KEY[method]: issuer, "flow": method.value},
            )

            dom = occurred.day
            payday = abs(dom - payday_day) <= payday_window or dom >= 29
            mult = float(org_mult.get(reason.value, 1.0))
            organic_day = (
                _weibull_day(rng, shape, org_window)
                if rng.random() < min(0.95, base_rate * mult) else None
            )
            reply_text, promise_offset, promise_kept, reply_intent = "", None, False, ""
            if rng.random() < reply_rate:
                intent = reply_intent = _pick(rng, intent_mix)
                pool = (_REPLIES[reason] if intent == "UNCLEAR"
                        else _BY_INTENT[intent])
                reply_text = pool[rng.randrange(len(pool))]
                if intent == "PROMISE":
                    promise_offset = PROMISE_OFFSETS[reply_text]
                    promise_kept = rng.random() < promise_kept_rate
            cases.append(Case(day=day, event=event, truth=CaseTruth(
                event_id=eid, customer_id=cid, method=method, true_reason=reason,
                organic_recovery_day=organic_day,
                response_propensity=_propensity(reason, payday),
                reply_text=reply_text, promise_offset_days=promise_offset,
                promise_kept=promise_kept, reply_intent=reply_intent,
                will_opt_out=rng.random() < opt_out_rate * 3,
                issuer=issuer, payday_aligned=payday, amount_paise=paise,
                occurred_at=occurred,
            )))
    cases.sort(key=lambda c: (c.day, c.event.event_id))
    return cases


def _propensity(reason: FailureReason, payday: bool) -> float:
    """P(customer acts | contacted), before channel and decay adjustment.

    Every branch resolves to a `calibration.yaml` value carrying a source. Where
    Razorpay documents the remedy, the source is Razorpay; where it does not, the
    source says ASSUMPTION in those words.
    """
    if reason is FailureReason.INSUFFICIENT_FUNDS:
        return float(cal("response_propensity.insufficient_funds_near_payday" if payday
                         else "response_propensity.insufficient_funds_far_from_payday"))
    if reason is FailureReason.MANDATE_PAUSED:
        return float(cal("response_propensity.mandate_paused"))
    if reason in (FailureReason.MANDATE_DEAD, FailureReason.INSTRUMENT_BLOCKED):
        # The CONTACT route. The DEBIT route is 0.0 by construction -- see
        # response_propensity.mandate_dead and WorldRuntime._p_debit.
        return float(cal("response_propensity.mandate_dead_reauth"))
    if reason is FailureReason.LIMIT_EXCEEDED:
        return float(cal("response_propensity.limit_exceeded"))
    if reason is FailureReason.ISSUER_DOWN:
        return float(cal("response_propensity.issuer_down"))
    return float(cal("action_response.platform_error_retry_success"))


def _generate_downtimes(
    rng: random.Random, sim: Mapping, start: datetime, horizon: int,
) -> list[DowntimeWindow]:
    dt_cfg = sim["downtime"]
    out: list[DowntimeWindow] = []
    for i in range(int(dt_cfg["events_per_run"])):
        method = PaymentMethod(_pick(rng, sim["method_mix"]))
        began = start + timedelta(days=rng.randrange(0, horizon),
                                  hours=rng.randrange(0, 24), minutes=rng.randrange(0, 60))
        hours = rng.expovariate(1.0 / float(dt_cfg["mean_duration_hours"]))
        out.append(DowntimeWindow(
            downtime_id=f"down_{i:03d}{rng.randrange(1000, 9999)}",
            method=method, severity=_pick(rng, dt_cfg["severity_mix"]), status="started",
            instrument={_INSTRUMENT_KEY[method]: rng.choice(_ISSUERS), "flow": method.value},
            started_at=began, resolved_at=began + timedelta(hours=min(hours, 36.0)),
        ))
    out.sort(key=lambda d: (d.started_at, d.downtime_id))
    return out
