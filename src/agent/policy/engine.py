"""`decide_policy` -- the gate.

PURE. No I/O, no LLM, no clock read, no randomness. Given a proposal, the event, the
customer, the history and `now`, it returns ALLOW / MODIFY / DENY carrying
`rules_evaluated` and `rules_fired` as PLURAL tuples, the strictest rule that fired,
its severity, its citation and who it binds.

Precedence: DENY beats MODIFY beats ALLOW. The reason code names the STRICTEST rule
that fired, where strictness is an explicit integer severity in `config/policy.yaml`
ordered by irreversibility of harm, with a deterministic tie-break on rule name --
never "whichever was checked first". The severity map is asserted to be a total order
by `tests/unit/test_severity_total_order.py`.

MODIFY is a COMPLETE replacement proposal, never a patch. Rules are evaluated in
descending severity against a RUNNING CANDIDATE, so a lower-severity window rule sees
what the higher-severity rules already did; then `decide_to_fixed_point` re-applies
the whole engine, with an iteration cap of 2, and there is a test asserting the
re-run yields ALLOW. Without that, a window MODIFY can land inside a cooldown and the
system violates its own policy while reporting success -- the most likely real safety
hole in the finished system.
"""

from __future__ import annotations

from datetime import datetime
from typing import Mapping, Sequence

from src.agent.policy.context import RuleContext
from src.agent.policy.rules import PREDICATES
from src.core.config import implemented_rules, load_policy
from src.core.enums import Decision, RuleBasis, RuleName
from src.core.types import (
    ActionProposal,
    Customer,
    EventHistory,
    FailureEvent,
    FiredRule,
    PolicyVerdict,
    RuleSpec,
)

MODIFY_ITERATION_CAP = 2

#: DENY beats MODIFY beats ALLOW.
_PRECEDENCE = {Decision.DENY: 2, Decision.MODIFY: 1, Decision.ALLOW: 0}


def active_rules() -> dict[RuleName, RuleSpec]:
    """The rules that actually run: implemented, and not switched off in config.

    `RECOVERY_AGENT_HOURS` is implemented and `enabled: false`, so it is EVALUATED and
    reported in `rules_evaluated` -- its predicate returns None because we are not a
    regulated lender. That is the point of it: the negative test is the artifact.
    """
    return {n: s for n, s in implemented_rules().items() if n in PREDICATES}


def _ordered(specs: Mapping[RuleName, RuleSpec]) -> list[RuleName]:
    """Descending severity, deterministic tie-break on rule name. The tie-break can
    never bite while the total-order test passes; it is here so that if someone
    lands a duplicate rank, the behaviour degrades to something deterministic rather
    than to iteration order."""
    return sorted(specs, key=lambda n: (-specs[n].severity, n.value))


def _fired(spec: RuleSpec, name: RuleName, decision: Decision, detail: str) -> FiredRule:
    return FiredRule(
        rule=name, decision=decision, severity=spec.severity, basis=spec.basis,
        citation=spec.citation if spec.basis is not RuleBasis.BUSINESS else "",
        binds=spec.binds, detail=detail, confidence=spec.confidence,
        effective_date=spec.effective_date,
    )


def decide_policy(
    proposal: ActionProposal,
    event: FailureEvent,
    customer: Customer,
    history: EventHistory,
    now: datetime,
    *,
    specs: Mapping[RuleName, RuleSpec] | None = None,
) -> PolicyVerdict:
    specs = specs if specs is not None else active_rules()
    order = _ordered(specs)
    candidate = proposal
    fired: list[FiredRule] = []

    for name in order:
        ctx = RuleContext(candidate, event, customer, history, now, specs)
        outcome = PREDICATES[name](ctx)
        if outcome is None:
            continue
        decision = outcome.decision
        fired.append(_fired(specs[name], name, decision, outcome.detail))
        if decision is Decision.MODIFY and outcome.modified is not None:
            candidate = outcome.modified

    evaluated = tuple(order)
    if not fired:
        return PolicyVerdict(decision=Decision.ALLOW, proposal=proposal,
                             rules_evaluated=evaluated, rules_fired=())

    strictest = max(fired, key=lambda f: (_PRECEDENCE[f.decision], f.severity,
                                          f.rule.value))
    denied = any(f.decision is Decision.DENY for f in fired)
    decision = Decision.DENY if denied else Decision.MODIFY

    return PolicyVerdict(
        decision=decision,
        proposal=proposal,
        rules_evaluated=evaluated,
        rules_fired=tuple(fired),
        strictest=strictest.rule,
        severity=strictest.severity,
        citation=strictest.citation,
        basis=strictest.basis,
        binds=strictest.binds,
        # A DENY carries no replacement: the executor must have nothing to send.
        modified_proposal=None if denied or candidate == proposal else candidate,
        detail=strictest.detail,
    )


def decide_to_fixed_point(
    proposal: ActionProposal,
    event: FailureEvent,
    customer: Customer,
    history: EventHistory,
    now: datetime,
    *,
    specs: Mapping[RuleName, RuleSpec] | None = None,
    cap: int = MODIFY_ITERATION_CAP,
) -> PolicyVerdict:
    """Re-apply the gate to its own replacement until it stops changing.

    The final verdict's `proposal` is always the ORIGINAL, so the audit trail records
    what was asked for; `modified_proposal` is what may actually be sent, and I1
    hashes THAT.
    """
    verdict = decide_policy(proposal, event, customer, history, now, specs=specs)
    for _ in range(cap):
        if verdict.decision is not Decision.MODIFY or verdict.modified_proposal is None:
            return verdict
        again = decide_policy(verdict.modified_proposal, event, customer, history, now,
                              specs=specs)
        if again.decision is Decision.DENY:
            return PolicyVerdict(
                decision=Decision.DENY, proposal=proposal,
                rules_evaluated=again.rules_evaluated,
                rules_fired=verdict.rules_fired + again.rules_fired,
                strictest=again.strictest, severity=again.severity,
                citation=again.citation, basis=again.basis, binds=again.binds,
                modified_proposal=None, detail=again.detail)
        if again.modified_proposal is None:
            return PolicyVerdict(
                decision=Decision.MODIFY, proposal=proposal,
                rules_evaluated=verdict.rules_evaluated,
                rules_fired=verdict.rules_fired,
                strictest=verdict.strictest, severity=verdict.severity,
                citation=verdict.citation, basis=verdict.basis, binds=verdict.binds,
                modified_proposal=verdict.modified_proposal, detail=verdict.detail)
        verdict = PolicyVerdict(
            decision=Decision.MODIFY, proposal=proposal,
            rules_evaluated=again.rules_evaluated,
            rules_fired=verdict.rules_fired + again.rules_fired,
            strictest=again.strictest, severity=again.severity,
            citation=again.citation, basis=again.basis, binds=again.binds,
            modified_proposal=again.modified_proposal, detail=again.detail)
    return verdict


class PolicyGate:
    """The `Gate` the harness holds for Arm C. Thin by design: all the behaviour is in
    the pure function above, so the tests can call it without a harness."""

    name = "policy.v1"

    def __init__(self, specs: Mapping[RuleName, RuleSpec] | None = None) -> None:
        self._specs = specs if specs is not None else active_rules()

    def evaluate(self, proposal, event, customer, history, now) -> PolicyVerdict:
        return decide_to_fixed_point(proposal, event, customer, history, now,
                                     specs=self._specs)
