"""docs/REGULATIONS.md and config/policy.yaml must agree.

A hand-maintained regulations table drifts from the code that enforces it, and the
drift is invisible until someone checks one row in front of you. So the doc is
GENERATED and this test regenerates it and diffs.
"""

from __future__ import annotations

import difflib

from src.core.config import load_policy
from src.core.enums import RuleBasis, RuleName
from src.ui.regdoc import TARGET, render


def test_the_generated_doc_matches_policy_yaml():
    want, got = render(), TARGET.read_text(encoding="utf-8")
    if want != got:
        diff = "\n".join(list(difflib.unified_diff(
            got.splitlines(), want.splitlines(),
            "docs/REGULATIONS.md", "generated", lineterm=""))[:40])
        raise AssertionError("docs/REGULATIONS.md is stale; run `make regdoc`\n" + diff)


def test_every_rule_appears_in_the_doc():
    doc = TARGET.read_text(encoding="utf-8")
    for name in RuleName:
        assert f"`{name.value}`" in doc, f"{name.value} is missing from REGULATIONS.md"


def test_every_regulatory_rule_shows_document_clause_date_and_binds():
    doc = TARGET.read_text(encoding="utf-8")
    for name, spec in load_policy().items():
        if spec.basis is not RuleBasis.REGULATORY:
            continue
        assert spec.effective_date in doc
        assert f"**Binds:** {spec.binds.value}" in doc


def test_no_business_rule_carries_a_citation_in_the_doc():
    doc = TARGET.read_text(encoding="utf-8")
    for name, spec in load_policy().items():
        if spec.basis is not RuleBasis.BUSINESS:
            continue
        section = doc.split(f"### `{name.value}`", 1)[1].split("### ")[0]
        assert "**Citation:**" not in section, f"{name.value} is dressed as law"
        assert "No citation, by schema" in section


def test_every_platform_rule_shows_a_url_and_a_confidence():
    doc = TARGET.read_text(encoding="utf-8")
    for name, spec in load_policy().items():
        if spec.basis is not RuleBasis.PLATFORM:
            continue
        section = doc.split(f"### `{name.value}`", 1)[1].split("### ")[0]
        assert "**Confidence:**" in section
        assert "razorpay.com/docs" in section or "NPCI" in section.upper()


def test_the_unverified_section_names_the_npci_403():
    doc = TARGET.read_text(encoding="utf-8")
    tail = doc.split("## UNVERIFIED", 1)[1]
    assert "403" in tail and "as reported" in tail


def test_the_doc_says_the_rs_100000_ceiling_is_not_available_here():
    doc = TARGET.read_text(encoding="utf-8")
    assert "Rs 1,00,000" in doc and "not reachable on a Razorpay rail" in doc
    assert "flat **Rs 15,000**" in doc


def test_the_doc_never_calls_a_merchant_debit_illegal():
    doc = TARGET.read_text(encoding="utf-8").lower()
    assert "illegal" not in doc.replace('never describe a merchant debit as "illegal"', "")
