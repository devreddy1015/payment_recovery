"""Module 7 — root-cause diagnosis. **DELIBERATE STUB.** See docs/DECISIONS.md D1.

The protocol is real and the passthrough is deterministic. What is absent is a model
call, and its absence is a decision rather than an omission.

The AMBIGUOUS bucket exists because *Razorpay itself* says, verbatim, that it "may
not have access to specific details regarding the failure reason, as customer banks
typically do not provide such information". A model asked to diagnose a failure whose
cause the payment processor does not have is being asked to hallucinate with good
manners. The honest output is an escalation with a rupee figure attached, and the
rupee value sitting in this bucket is reported in the eval table rather than hidden.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from src.agent.tier0.classify import Classification
from src.core.enums import FailureReason
from src.core.types import FailureEvent

VERSION = "diagnose.stub.v1"


@dataclass(frozen=True, slots=True)
class Diagnosis:
    reason: FailureReason
    confidence: float
    rationale: str
    escalate: bool
    #: Populated only by a model-backed implementation. Always None in the stub, and
    #: the audit record carries the None so "no model was called" is in the log.
    model_name: str | None = None
    prompt_version: str | None = None


@runtime_checkable
class Diagnoser(Protocol):
    """The seam a model-backed implementation would fill. Frozen so that adding one
    later is a substitution rather than a re-plumb."""

    version: str

    def diagnose(self, event: FailureEvent, classification: Classification) -> Diagnosis: ...


class PassthroughDiagnoser:
    """The stub. Deterministic, zero tokens, and it escalates rather than guesses."""

    version = VERSION

    def diagnose(self, event: FailureEvent, classification: Classification) -> Diagnosis:
        if not classification.is_ambiguous:
            return Diagnosis(classification.reason, 1.0, classification.detail,
                             escalate=False)
        why = ("the vendor documents this reason as one it may not have details for"
               if classification.vendor_says_unknown
               else "the reason string is outside the mapped set")
        return Diagnosis(FailureReason.AMBIGUOUS, 0.0,
                         f"escalated: {why}", escalate=True)
