"""Arm D's gate: the REAL predicates, evaluated, counted, and then ignored.

Arm D is byte-identical to Arm C except for this object. That is what makes the
number it produces the price of THE GATE rather than the price of a different agent.

The same code that turns CI red is the measurement instrument. The predicates that
`assert` in `tests/invariants/` are the predicates that `count` here -- there is no
second implementation, and a second implementation is exactly how a "price of
compliance" number becomes meaningless.

The counter is `policy_breaches` and it is **a count of my encoded predicates on a
synthetic population**. It is not a legal finding and nothing in this repo says it is.
"""

from __future__ import annotations

from datetime import datetime

from src.agent.policy.engine import active_rules, decide_to_fixed_point
from src.core.enums import Decision
from src.core.types import PolicyVerdict


class CountingNullPolicy:
    """Always ALLOW. Records what the real gate WOULD have said, on the verdict, so
    the breach count is derivable from `audit.jsonl` alone rather than from a side
    channel the log cannot corroborate."""

    name = "null.counting.v1"

    def __init__(self, specs=None) -> None:
        self._specs = specs if specs is not None else active_rules()

    def evaluate(self, proposal, event, customer, history, now: datetime) -> PolicyVerdict:
        real = decide_to_fixed_point(proposal, event, customer, history, now,
                                     specs=self._specs)
        return PolicyVerdict(
            decision=Decision.ALLOW,
            proposal=proposal,
            rules_evaluated=real.rules_evaluated,
            # The rules that FIRED are kept verbatim, DENY decisions and all. A
            # verdict that says ALLOW while carrying two DENY rules is exactly the
            # honest record: these predicates would have refused; this arm proceeded.
            rules_fired=real.rules_fired,
            strictest=real.strictest, severity=real.severity, citation=real.citation,
            basis=real.basis, binds=real.binds,
            modified_proposal=None,          # the gate is removed: nothing is rewritten
            detail=f"GATE REMOVED -- would have been {real.decision.value}"
                   f"{f' ({real.strictest.value})' if real.strictest else ''}",
        )
