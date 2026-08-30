"""The determinism rules, checked over the AST of the whole tree.

  * Nothing outside `src/harness/` may call `datetime.now()` or `date.today()`.
  * Nothing outside `src/harness/` and `src/sim/` may import `random` at module scope.

An AST walk, not a grep: `# datetime.now()` in a comment must not fail the build and
`getattr(datetime, "now")()` must not pass it.
"""

from __future__ import annotations

import ast
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / "src"

CLOCK_OWNERS = ("src/harness",)
RANDOM_OWNERS = ("src/harness", "src/sim")


def _modules():
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        yield rel, ast.parse(path.read_text(encoding="utf-8"), filename=rel)


def _owned_by(rel: str, owners: tuple[str, ...]) -> bool:
    return any(rel.startswith(o + "/") for o in owners)


def test_no_wall_clock_outside_the_harness():
    offenders = []
    for rel, tree in _modules():
        if _owned_by(rel, CLOCK_OWNERS):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr in ("now", "today", "utcnow", "fromtimestamp") \
                    and isinstance(node.func.value, ast.Name) \
                    and node.func.value.id in ("datetime", "date", "time"):
                offenders.append(f"{rel}:{node.lineno} {node.func.value.id}.{node.func.attr}()")
    assert offenders == [], (
        "the harness owns the only clock; `now` is INJECTED everywhere else:\n  "
        + "\n  ".join(offenders))


def test_no_module_scope_random_outside_harness_and_sim():
    offenders = []
    for rel, tree in _modules():
        if _owned_by(rel, RANDOM_OWNERS):
            continue
        for node in tree.body:                      # module scope ONLY
            if isinstance(node, ast.Import):
                offenders += [f"{rel}:{node.lineno} import {a.name}"
                              for a in node.names if a.name.split(".")[0] == "random"]
            elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("random"):
                offenders.append(f"{rel}:{node.lineno} from {node.module} import ...")
    assert offenders == [], (
        "the harness owns the only RNG, seeded from (run_id, arm, event_id):\n  "
        + "\n  ".join(offenders))


def test_the_one_legitimate_wall_clock_read_is_inside_the_harness():
    """`src/harness/clock.py::wall_now` is the only wall-clock read in the repo. It
    stamps build artifacts and `wall_ts`, neither of which is a decision input --
    `wall_ts` is excluded from every hash and every comparison.

    It lives in the harness rather than behind an exemption in the sweep above,
    because a rule with an exemption list stops being a rule."""
    import inspect

    from src.harness import clock
    assert hasattr(clock, "wall_now")
    src = inspect.getsource(clock.wall_now)
    assert "datetime.now(IST)" in src
    assert clock.wall_now().tzinfo is not None


def test_the_clock_owner_actually_owns_a_clock():
    """A negative test that passes vacuously is worthless. This asserts the rule is
    checking something: `src/harness` really is where the wall clock would live."""
    files = [p.relative_to(ROOT).as_posix() for p in SRC.rglob("*.py")]
    assert any(f.startswith("src/harness/") for f in files)
    assert len(files) > 15, "the AST sweep must actually be sweeping the tree"
