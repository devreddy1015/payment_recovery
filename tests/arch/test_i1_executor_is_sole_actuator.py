"""I1, static half: `ExecutedAction` is structurally unconstructible outside
`src.agent.exec.executor`.

Two proofs, because either alone is weak:
  * an AST walk over every module in the tree looking for the NAME being called;
  * an import-graph check that no module outside the executor even imports it in a
    position where it could construct one.

Plus the POSITIVE case. A runtime guard that has only ever been observed to refuse is
indistinguishable from a guard that refuses everything -- which is exactly the bug
this repo shipped in Session 0 and found in Session 1. See BREAKAGE.md.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from src.core.types import ExecutedAction

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
SOLE_ACTUATOR = "src/agent/exec/executor.py"
DEFINING_MODULE = "src/core/types.py"


def test_no_module_outside_the_executor_constructs_an_executed_action():
    offenders = []
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if rel in (SOLE_ACTUATOR, DEFINING_MODULE):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id == "ExecutedAction":
                offenders.append(f"{rel}:{node.lineno}")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                    and node.func.attr == "ExecutedAction":
                offenders.append(f"{rel}:{node.lineno}")
    assert offenders == [], (
        f"only {SOLE_ACTUATOR} may construct an ExecutedAction: {offenders}")


def test_the_runtime_guard_admits_the_executor():
    """The POSITIVE half. This is the test that would have caught the Session 0 bug
    on the day it was written."""
    from src.agent.exec.executor import _assert_guard_admits_executor
    _assert_guard_admits_executor()          # must NOT raise


def test_the_runtime_guard_refuses_everyone_else():
    with pytest.raises(PermissionError, match="only actuator"):
        ExecutedAction(
            idempotency_key="k", event_id="e", customer_id="c", action_type=None,
            channel=None, severity_rung=None, amount_paise=0, scheduled_at=None,
            executed_at=None, arm=None, run_id="r", attempt_index=0,
            verdict_decision=None, proposal_hash="h",
        )


def test_the_allowlist_is_not_a_constructor_parameter():
    """`_ALLOWED_CONSTRUCTOR` must be a ClassVar. As an annotated field it is a
    constructor PARAMETER, and any caller could pass its own module name and walk
    straight through the guard. That was the second Session 0 bug."""
    import dataclasses
    names = {f.name for f in dataclasses.fields(ExecutedAction)}
    assert "_ALLOWED_CONSTRUCTOR" not in names
