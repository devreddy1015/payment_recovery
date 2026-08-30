"""The three-way provenance schema, machine-checked.

  REGULATORY -> citation + effective_date + binds, and NO rationale.
  PLATFORM   -> a razorpay.com/docs or NPCI citation + a confidence.
  BUSINESS   -> NO citation, and a free-text rationale.

The distinction between these three is the entire credibility argument. Dressing our
own default as a legal requirement is the exact failure mode the schema prevents, so
it is checked rather than promised.
"""

from __future__ import annotations

import re

import pytest

from src.core.config import CONFIG_DIR, ProvenanceError, load_policy, validate_rule
from src.core.enums import Binds, Confidence, RuleBasis, RuleName


def test_every_rule_has_valid_provenance():
    policy = load_policy()
    assert set(policy) == set(RuleName), "policy.yaml must cover RuleName exhaustively"
    for name, spec in policy.items():
        if spec.basis is RuleBasis.REGULATORY:
            assert spec.citation and spec.effective_date, name
            assert spec.binds is not Binds.NONE, name
            assert not spec.rationale, f"{name}: cite the instrument, do not rationalise it"
        elif spec.basis is RuleBasis.PLATFORM:
            assert "razorpay.com/docs" in spec.citation or "NPCI" in spec.citation.upper(), name
            assert spec.confidence in (Confidence.PRIMARY, Confidence.REPORTED), name
        else:
            assert not spec.citation, f"{name}: a BUSINESS default must not cite an instrument"
            assert spec.rationale, name


def test_a_business_rule_carrying_a_citation_is_a_build_failure():
    with pytest.raises(ProvenanceError, match="must NOT carry a citation"):
        validate_rule({"name": "DISPUTE_HOLD", "basis": "BUSINESS", "severity": 1,
                       "citation": "RBI/DPSS/2026-27/396", "rationale": "x"})


def test_a_regulatory_rule_without_binds_is_a_build_failure():
    with pytest.raises(ProvenanceError, match="requires `binds`"):
        validate_rule({"name": "TCCCPR_TIME_BAND", "basis": "REGULATORY", "severity": 1,
                       "citation": "TCCCPR 2018", "effective_date": "2018-07-19"})


def test_a_platform_rule_citing_something_that_is_not_razorpay_or_npci_fails():
    with pytest.raises(ProvenanceError, match="razorpay.com/docs or NPCI"):
        validate_rule({"name": "CARD_RETRY_UNAVAILABLE", "basis": "PLATFORM", "severity": 1,
                       "citation": "https://example.com/blog", "confidence": "PRIMARY"})


def test_the_npci_window_rule_is_marked_reported_not_primary():
    """npci.org.in returns 403 to automated fetch and we have NOT read the PDF. If
    this ever flips to PRIMARY without someone reading the circular, the video's
    "as reported" caveat has silently become a false claim."""
    spec = load_policy()[RuleName.UPI_AUTOPAY_EXECUTION_WINDOW]
    assert spec.confidence is Confidence.REPORTED
    assert "as reported" in spec.citation.lower()


def test_the_predebit_rule_binds_the_issuer_not_the_merchant():
    """cl.6(a) binds the ISSUER. It reaches a merchant only via cl.10(c). Never call
    a merchant debit "illegal" under 6(a) -- this test is what stops that phrase
    getting into the repo by accident."""
    spec = load_policy()[RuleName.PREDEBIT_NOTICE_NOT_MATURE]
    assert spec.binds is Binds.ISSUER
    assert "6(a)" in spec.citation and "RBI/DPSS/2026-27/396" in spec.citation


def test_the_recurring_limit_is_flat_15k_with_no_category_exception():
    """On a Razorpay rail the limit is a flat Rs 15,000. RBI's Rs 1,00,000 category
    ceiling for insurance / MF / credit-card bills is CONTEXT, not an available
    behaviour, and conflating the two is the most seductive error available here."""
    spec = load_policy()[RuleName.RAZORPAY_RECURRING_LIMIT_15K]
    assert spec.params["limit_paise"] == 1_500_000
    assert "razorpay.com/docs" in spec.citation


def test_time_band_cites_schedule_two_not_schedule_one():
    spec = load_policy()[RuleName.TCCCPR_TIME_BAND]
    assert "Schedule-II" in spec.citation
    assert "Schedule I" not in spec.citation
    assert spec.params["permitted_start"] == "10:00"
    assert spec.params["permitted_end"] == "21:00"


def test_the_lender_rule_is_default_off_and_does_not_cite_the_repealed_circular():
    spec = load_policy()[RuleName.RECOVERY_AGENT_HOURS]
    assert spec.enabled is False, "we are a merchant-side tool, not a regulated lender"
    assert spec.binds is Binds.LENDER
    assert "2022-23/108" not in spec.citation, "that instrument is not the live one"
    assert "Responsible Business Conduct" in spec.citation


def test_every_citation_resolves_against_the_source_register():
    """Nothing may cite an instrument that docs/REGULATIONS-SOURCE.md -- the
    adversarial fact-check register -- has never heard of.

    Anchors checked are the parts a fact-checker would look up: acronyms
    (TCCCPR, DPDP, RBI) and document numbers (anything with a slash in it, e.g.
    RBI/DPSS/2026-27/396, DOR.RRC.REC.302/33-01-010/2025-26). Session 2 generates
    docs/REGULATIONS.md from policy.yaml and diffs the two; this is the check that
    holds until then, and it is the one that catches a citation invented in code."""
    register = (CONFIG_DIR.parent / "docs" / "REGULATIONS-SOURCE.md").read_text(encoding="utf-8")
    missing = []
    for name, spec in load_policy().items():
        if spec.basis is not RuleBasis.REGULATORY:
            continue
        anchors = set(re.findall(r"[A-Z]{3,}", spec.citation))
        anchors |= set(re.findall(r"[A-Za-z][\w.-]*/[\w./-]+", spec.citation))
        assert anchors, f"{name.value}: citation has no checkable anchor"
        missing += [f"{name.value}: {a!r}" for a in sorted(anchors) if a not in register]
    assert missing == [], f"citations not present in the fact-check register: {missing}"
