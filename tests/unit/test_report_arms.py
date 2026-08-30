"""`make report` crashed with `KeyError: <Arm.B_PRIME>` because Session 8 added an arm
to `headline.ARMS` and nothing forced the report's label map to follow. The report is
the one build target with no other test standing behind it, so the drift only surfaced
by running it. These two tests are that missing force.

They are deliberately about the SET and the KEYS, not about the rendering: a report
that silently omits an arm is the same defect as one that crashes, and only one of the
two is loud.
"""

from __future__ import annotations

from src.core.enums import Arm
from src.eval.headline import ARMS
from src.eval.report import DISPLAY, LABEL


def test_display_covers_every_arm_the_headline_runs() -> None:
    """Exactly, in both directions. An arm that is run but not displayed is a silently
    dropped counterfactual; one displayed but not run is a KeyError at build time."""
    assert set(DISPLAY) == set(ARMS)
    assert len(DISPLAY) == len(set(DISPLAY)) == len(ARMS)


def test_every_displayed_arm_has_a_label() -> None:
    assert set(LABEL) == set(DISPLAY)


def test_b_prime_is_displayed_next_to_b_not_in_run_order() -> None:
    """Run order puts B-prime last, because its contact budget is Arm C's realised one
    at the same seed. Reading order puts it beside the arm it is a variant of."""
    assert DISPLAY.index(Arm.B_PRIME) == DISPLAY.index(Arm.B) + 1
    assert ARMS[-1] is Arm.B_PRIME
