"""The severity map is a TOTAL ORDER over RuleName with no duplicate ranks.

The verdict names the STRICTEST rule that fired. If two rules share a rank the
"strictest" becomes whichever the engine happened to evaluate first, and the citation
printed on screen is then an artefact of iteration order. That is a subtle way to be
confidently wrong in front of a panel.
"""

from __future__ import annotations

from src.core.config import load_policy
from src.core.enums import RuleName


def test_severity_is_a_total_order_covering_every_rule():
    policy = load_policy()
    assert set(policy) == set(RuleName)
    ranks = [s.severity for s in policy.values()]
    assert len(set(ranks)) == len(ranks), "duplicate severity ranks make `strictest` ambiguous"


def test_severity_is_ordered_by_irreversibility_of_harm():
    """Not merely distinct -- ordered for a reason we can say out loud. Contacting a
    customer who revoked consent is worse than contacting one nine minutes early."""
    p = load_policy()
    assert p[RuleName.CONSENT_REVOKED_90D].severity > p[RuleName.TCCCPR_TIME_BAND].severity
    assert p[RuleName.PREDEBIT_NOTICE_NOT_MATURE].severity > p[RuleName.OUTREACH_BUDGET].severity
    assert p[RuleName.MANDATE_INELIGIBLE].severity > p[RuleName.COOLDOWN_ACTIVE].severity
    assert p[RuleName.CONSENT_REVOKED_90D].severity == max(s.severity for s in p.values())


def test_ranks_are_stable_under_reload():
    a = {n: s.severity for n, s in load_policy().items()}
    load_policy.cache_clear()
    b = {n: s.severity for n, s in load_policy().items()}
    assert a == b
