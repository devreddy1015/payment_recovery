"""Config loading and provenance validation. Every threshold lives in config/."""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Any, Mapping

import yaml

from src.core.enums import Binds, Confidence, RuleBasis, RuleName
from src.core.types import RuleSpec

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


class ProvenanceError(ValueError):
    """A rule violated the three-way provenance schema. This is a build failure,
    not a warning: the whole credibility argument is that the distinction between
    REGULATORY, PLATFORM and BUSINESS is machine-checked."""


@functools.lru_cache(maxsize=None)
def load_yaml(name: str) -> Mapping[str, Any]:
    return yaml.safe_load((CONFIG_DIR / name).read_text(encoding="utf-8"))


def validate_rule(raw: Mapping[str, Any]) -> RuleSpec:
    name = RuleName(raw["name"])
    basis = RuleBasis(raw["basis"])
    citation = str(raw.get("citation", "")).strip()
    rationale = str(raw.get("rationale", "")).strip()
    conf = raw.get("confidence")

    if basis is RuleBasis.REGULATORY:
        if not citation:
            raise ProvenanceError(f"{name.value}: REGULATORY requires a citation")
        if not raw.get("effective_date"):
            raise ProvenanceError(f"{name.value}: REGULATORY requires an effective_date")
        if not raw.get("binds"):
            raise ProvenanceError(f"{name.value}: REGULATORY requires `binds`")
        if rationale:
            raise ProvenanceError(
                f"{name.value}: REGULATORY must not carry a rationale -- cite the instrument"
            )
    elif basis is RuleBasis.PLATFORM:
        if not citation:
            raise ProvenanceError(f"{name.value}: PLATFORM requires a citation URL")
        if not ("razorpay.com/docs" in citation or "npci" in citation.lower()):
            raise ProvenanceError(
                f"{name.value}: PLATFORM citation must be a razorpay.com/docs or NPCI source, "
                f"got {citation!r}"
            )
        if not conf:
            raise ProvenanceError(f"{name.value}: PLATFORM requires a confidence")
    elif basis is RuleBasis.BUSINESS:
        if citation:
            raise ProvenanceError(
                f"{name.value}: BUSINESS must NOT carry a citation. Dressing our own default "
                "as a legal requirement is the exact failure mode this schema prevents."
            )
        if not rationale:
            raise ProvenanceError(f"{name.value}: BUSINESS requires a free-text rationale")

    return RuleSpec(
        name=name,
        basis=basis,
        severity=int(raw["severity"]),
        enabled=bool(raw.get("enabled", True)),
        citation=citation,
        effective_date=str(raw.get("effective_date", "")),
        binds=Binds(raw["binds"]) if raw.get("binds") else Binds.NONE,
        confidence=Confidence(conf) if conf else None,
        rationale=rationale,
        params=raw.get("params", {}) or {},
    )


@functools.lru_cache(maxsize=None)
def load_policy() -> dict[RuleName, RuleSpec]:
    raw = load_yaml("policy.yaml")
    specs = [validate_rule(r) for r in raw["rules"]]

    sev = [s.severity for s in specs]
    if len(set(sev)) != len(sev):
        dupes = sorted({s for s in sev if sev.count(s) > 1})
        raise ProvenanceError(f"severity must be a TOTAL ORDER; duplicate ranks: {dupes}")
    if {s.name for s in specs} != set(RuleName):
        raise ProvenanceError("policy.yaml must cover RuleName exhaustively")

    return {s.name: s for s in specs}


def implemented_rules() -> dict[RuleName, RuleSpec]:
    """Rules whose predicate exists today. `pending_session` marks the ones that do
    not; `enabled: false` alone means implemented but off by default (the
    RECOVERY_AGENT_HOURS case, which is the point of its negative test)."""
    raw = {r["name"]: r for r in load_yaml("policy.yaml")["rules"]}
    return {
        n: s for n, s in load_policy().items()
        if "pending_session" not in raw[n.value]
    }


@functools.lru_cache(maxsize=None)
def calibration_sources() -> dict[str, str]:
    """Flatten calibration.yaml to {dotted_path: source}. Empty source == build failure."""
    out: dict[str, str] = {}

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            if "value" in node:
                out[path.lstrip(".")] = str(node.get("source", "")).strip()
                return
            for k, v in node.items():
                walk(v, f"{path}.{k}")

    walk(load_yaml("calibration.yaml"), "")
    return out


def cal(path: str) -> Any:
    """Read a calibrated value by dotted path. Raises if it has no source."""
    node: Any = load_yaml("calibration.yaml")
    for part in path.split("."):
        node = node[part]
    if not str(node.get("source", "")).strip():
        raise ProvenanceError(f"calibration parameter {path!r} has no source")
    return node["value"]
