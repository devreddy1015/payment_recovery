"""`recovery explain --proposal <file>` -- the rule ladder, with citations.

Everyone will have a policy engine. Almost nobody will have the command that prints
the ladder it walked, with the clause, the effective date and who the instrument
actually binds, in a form a compliance reviewer could check line by line.

DENY is the only red on screen.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from rich.console import Console
from rich.text import Text

from src.agent.policy.engine import active_rules, decide_to_fixed_point
from src.core.enums import (
    ActionType,
    Channel,
    ChannelSeverity,
    ConsentBasis,
    ContractStatus,
    Decision,
    MandateState,
    MessageCategory,
    PaymentMethod,
    PreferenceStatus,
    RuleBasis,
    Surface,
)
from src.core.types import (
    IST,
    ActionProposal,
    Customer,
    EventHistory,
    FailureEvent,
    Money,
    PolicyVerdict,
    ensure_ist,
    rupees_short,
)

WIDTH = 80


ROOT = Path(__file__).resolve().parents[2]


def short_path(path: Path) -> str:
    """The repo-relative form of a path that is about to be echoed into a frame.

    Two reasons, and the second is the one that bites. An absolute path blows the 80
    columns open and prints the operator's home directory on camera. And relativising
    against the *working directory* would make the frame's text depend on the shell
    that produced it -- so `make explain` from the root, the same call from a test,
    and the same call from the page generator would render three different lines, and
    a frame whose text depends on the operator's shell is not a frame a test can pin.
    """
    p = Path(path)
    try:
        return str(p.resolve().relative_to(ROOT))
    except ValueError:                                      # outside the checkout
        pass
    try:
        rel = os.path.relpath(p, Path.cwd())
    except ValueError:                                      # different drive
        return p.name
    return rel if len(rel) <= len(str(p)) else str(p)


def short_citation(fired) -> str:
    """The frame is protected geometry at 80 columns and a full citation string does
    not fit. Compress to document + clause + date, which is exactly what a reader
    needs to look it up. The full string is in docs/REGULATIONS.md and in the log."""
    c = fired.citation
    for cut in (" (", " / ", "; "):
        if cut in c:
            c = c.split(cut)[0]
    c = c.strip().rstrip(",")
    if fired.basis is RuleBasis.REGULATORY and fired.effective_pretty:
        c = f"{c}, {fired.effective_pretty}"
    if fired.confidence is not None and fired.confidence.value == "REPORTED":
        c = f"{c} (as reported)"
    return c[:44]


def _dt(raw: str | None) -> datetime | None:
    return ensure_ist(datetime.fromisoformat(raw)) if raw else None


def load_case(path: Path) -> tuple[ActionProposal, FailureEvent, Customer, EventHistory, datetime]:
    d: Mapping[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    now = ensure_ist(datetime.fromisoformat(d["now"]))
    c = d["customer"]
    customer = Customer(
        customer_id=c["customer_id"], name=c.get("name", ""),
        consent_basis=ConsentBasis(c["consent_basis"]),
        preference_status=PreferenceStatus(c["preference_status"]),
        contract_status=ContractStatus(c["contract_status"]),
        is_regulated_lender_customer=bool(c.get("is_regulated_lender_customer", False)),
        consent_revoked_at=_dt(c.get("consent_revoked_at")),
        dispute_open=bool(c.get("dispute_open", False)),
    )
    e = d["event"]
    event = FailureEvent(
        event_id=e["event_id"], surface=Surface(e["surface"]),
        customer_id=customer.customer_id, occurred_at=ensure_ist(
            datetime.fromisoformat(e["occurred_at"])),
        amount_paise=Money(int(e["amount_paise"])), method=PaymentMethod(e["method"]),
        subscription_id=e.get("subscription_id"),
        error_code=e.get("error_code", ""), error_source=e.get("error_source", "unknown"),
        error_step=e.get("error_step", "unknown"),
        error_reason=e.get("error_reason", "payment_failed"),
        auth_attempts=int(e.get("auth_attempts", 0)),
        mandate_state=MandateState(e.get("mandate_state", "none")),
        notification_object_present=bool(e.get("notification_object_present", False)),
        pre_debit_notice_sent_at=_dt(e.get("pre_debit_notice_sent_at")),
        merchant_name=e.get("merchant_name", ""),
    )
    p = d["proposal"]
    proposal = ActionProposal(
        event_id=event.event_id, customer_id=customer.customer_id,
        action_type=ActionType(p["action_type"]),
        scheduled_at=ensure_ist(datetime.fromisoformat(p["scheduled_at"])),
        amount_paise=Money(int(p.get("amount_paise", event.amount_paise))),
        channel=Channel(p.get("channel", "none")),
        severity_rung=ChannelSeverity[p.get("severity_rung", "SILENT_RETRY")],
        purpose=MessageCategory(p.get("purpose", "TRANSACTIONAL")),
        attempt_index=int(p.get("attempt_index", 0)),
        method=PaymentMethod(p.get("method", event.method.value)),
        proposer=p.get("proposer", "fixture"), slots=p.get("slots", {}),
        body=p.get("body"),
    )
    h = d.get("history", {})
    history = EventHistory(
        customer_id=customer.customer_id, now=now,
        opt_out_at=_dt(h.get("opt_out_at")),
        dispute_open=bool(h.get("dispute_open", False)),
        last_pre_debit_notice_at=_dt(h.get("last_pre_debit_notice_at")),
        last_transaction_at=_dt(h.get("last_transaction_at")),
    )
    return proposal, event, customer, history, now


def render_header(event: FailureEvent, console: Console) -> None:
    head = (f"{event.event_id}  {event.customer_id}  "
            f'"{event.merchant_name}"  {rupees_short(event.amount_paise)}')
    tail = f"method={event.method.value}"
    # A real merchant name is longer than a fixture one and pushes this past 80.
    if len(head) + 2 + len(tail) <= WIDTH:
        console.print(Text(f"{head}  {tail}", style="bold"))
    else:
        console.print(Text(head, style="bold"))
        console.print(Text(tail, style="bold"))


def _split_detail(detail: str, first: int = 30, cont: int = 46) -> tuple[str, list[str]]:
    """The rule detail shares its line with the rule name, the decision and the
    severity, which leaves it 30 columns. Everything past that moves down."""
    words, lines, cur, width = detail.split(), [], "", first
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur, width = w, cont
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return (lines[0] if lines else ""), lines[1:]


def render_policy(verdict: PolicyVerdict, proposal: ActionProposal,
                  console: Console) -> None:
    """The ladder alone, with no event header. `recovery try` prints one header and
    then several of these, because tier 0 can propose more than one action for a
    single failure -- and two renderers would drift within a session."""
    head = (f"  propose  {proposal.action_type.value} "
            f"{rupees_short(proposal.amount_paise)}   "
            f"{proposal.scheduled_at:%Y-%m-%d %H:%M} IST")
    tail = f"proposer={proposal.proposer}"
    # `SEND_PRE_DEBIT_NOTICE` is nine characters longer than `RETRY_DEBIT` and pushes
    # this line past the protected 80. The proposer moves down rather than wrapping:
    # a soft-wrapped frame in a demo reads as a frame nobody looked at.
    if len(head) + 6 + len(tail) <= WIDTH:
        console.print(f"{head}      {tail}")
    else:
        console.print(head)
        console.print(f"{'':11s}{tail}")
    console.print("")
    console.print(f"  policy   {len(verdict.rules_evaluated)} rules evaluated, "
                  f"{len(verdict.rules_fired)} fired:")
    # ASCENDING severity, so the strictest rule sits immediately above the VERDICT
    # line it produced. The engine evaluates in descending severity; display order is
    # a reading decision and is deliberately the other way round.
    for f in sorted(verdict.rules_fired, key=lambda r: (r.severity, r.rule.value)):
        head, rest = _split_detail(f.detail)
        line = Text(f"    {f.rule.value:<29s} {f.decision.value:<7s} "
                    f"sev {f.severity:<3d} {head}")
        if f.decision is Decision.DENY:
            line.stylize("bold red", 34, 41)
        console.print(line)
        # `ISSUER_DOWN` names the downtime id, the severity and the instrument it
        # covers, which is the whole reason its refusal is checkable -- so the detail
        # gets continuation lines rather than a truncation. It lands at the same
        # indent as the citation below it, which is where the eye already is.
        for chunk in rest:
            console.print(f'{"":34s}{chunk}')
        if f.basis is RuleBasis.BUSINESS:
            console.print(f'{"":34s}[dim]BUSINESS default -- no citation, by schema[/]')
        else:
            console.print(f'{"":34s}[dim]{short_citation(f)}[/]')
            if f.binds.value == "issuer":
                console.print(f'{"":34s}[dim]binds=issuer -> reaches us via cl.10(c)[/]')
    console.print("")
    v = Text(f"  VERDICT  {verdict.decision.value}   "
             f"rule={verdict.strictest.value if verdict.strictest else '-'}   "
             f"(strictest of {len(verdict.rules_fired)})")
    v.stylize("bold red" if verdict.decision is Decision.DENY else "bold", 11, 11 + 6)
    console.print(v)
    if verdict.decision is Decision.DENY:
        console.print("  EXECUTOR refused.    0 debits.    0 messages.")
    elif verdict.modified_proposal is not None:
        m = verdict.modified_proposal
        console.print(f"  REPLACEMENT  {m.action_type.value}  "
                      f"{m.scheduled_at:%Y-%m-%d %H:%M} IST  "
                      f"rung={m.severity_rung.name}")
        console.print(f'{"":15s}purpose={m.purpose.value}  '
                      f"a complete proposal, never a patch")
    console.print("")


def render(verdict: PolicyVerdict, proposal: ActionProposal, event: FailureEvent,
           console: Console) -> None:
    """The whole `recovery explain` frame: header, then ladder. `docs/DEMO.md` pins
    this composition and `tests/unit/test_explain_frame.py` checks it line by line."""
    render_header(event, console)
    render_policy(verdict, proposal, console)


def explain(path: Path, console: Console | None = None) -> int:
    # Injectable so `make walkthrough` can capture this frame at a known width
    # with rich's colour intact, and so a test can diff it against the committed
    # page. A renderer that owns its own console can only be checked by eye.
    proposal, event, customer, history, now = load_case(path)
    verdict = decide_to_fixed_point(proposal, event, customer, history, now,
                                    specs=active_rules())
    console = console or Console(width=WIDTH, highlight=False)
    console.print(Text(f"$ recovery explain --proposal {short_path(path)}",
                       style="bold"))
    console.print("")
    render(verdict, proposal, event, console)
    return 0
