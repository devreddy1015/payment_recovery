"""`recovery parse --eval` -- the reply-understanding evaluation.

**This module will not report an accuracy number without a hand-labelled corpus, and
it will not invent one.**

`tests/fixtures/replies.jsonl` is meant to hold 30 hand-labelled romanised Hinglish
replies, of which a 10-item HELD-OUT split was committed BEFORE any prompt existed,
with that commit hash quoted in the README. That file is not in this repo.

The tempting shortcut is to label the simulator's own generated replies and report a
number. That number would be the parser agreeing with the generator I also wrote --
circular in exactly the way the whole `src/sim` firewall exists to prevent -- and the
README's honesty section would then have to admit it, which converts the headline
asset into a self-inflicted wound. So: the machinery is here, complete and tested,
and it refuses.

What it prints when the corpus exists: a 5x5 confusion matrix, per-intent precision
and recall with **Wilson score intervals** beside every cell count, the DEV-versus-
HELD-OUT gap as its own line, and THREE FAILURE ROWS by default -- not behind a flag,
with the model's wrong answer next to the label. The rigour signal is the printed
failure table, not the corpus size.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from math import sqrt
from pathlib import Path
from typing import Sequence

from rich import box
from rich.console import Console
from rich.table import Table

from src.agent.lang.parse import LexicalIntent, parse
from src.core.enums import Intent
from src.core.types import IST, ensure_ist

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "tests" / "fixtures" / "replies.jsonl"
INTENTS = tuple(Intent)


class CorpusMissing(FileNotFoundError):
    """Deliberately fatal. See the module docstring."""


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval. NOT the normal approximation.

    At n=30 with a per-intent count in single digits, the normal approximation
    produces intervals that run below 0 and above 1, which is not a rounding problem
    but a wrong answer -- and it is widest exactly where this corpus is thinnest.
    """
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, centre - half), min(1.0, centre + half))


@dataclass(frozen=True, slots=True)
class Labelled:
    text: str
    intent: Intent
    message_at: str
    split: str                      # "dev" | "held_out"
    promised_date: str | None = None


def load_corpus(path: Path | None = None) -> list[Labelled]:
    path = path or CORPUS
    if not path.exists():
        raise CorpusMissing(
            f"{path.relative_to(ROOT)} is missing.\n\n"
            "  This is the 30 hand-labelled Hinglish replies, with a 10-item held-out\n"
            "  split committed BEFORE any prompt existed. It is a PREREQUISITE, not an\n"
            "  output: labelling the simulator's own generated replies would measure the\n"
            "  parser against a generator written by the same person, which is circular\n"
            "  in exactly the way the src/sim firewall exists to prevent.\n\n"
            "  Format, one JSON object per line:\n"
            '    {"text": "kal kar dunga pakka", "intent": "PROMISE",\n'
            '     "message_at": "2026-09-12T11:04:00+05:30",\n'
            '     "promised_date": "2026-09-13", "split": "dev"}\n\n'
            "  intent is one of: " + ", ".join(i.value for i in INTENTS))
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        out.append(Labelled(text=d["text"], intent=Intent(d["intent"]),
                            message_at=d["message_at"], split=d.get("split", "dev"),
                            promised_date=d.get("promised_date")))
    return out


@dataclass(frozen=True, slots=True)
class Prediction:
    item: Labelled
    predicted: Intent
    predicted_date: str | None

    @property
    def correct(self) -> bool:
        return self.predicted is self.item.intent

    @property
    def date_correct(self) -> bool:
        return (self.predicted_date or None) == (self.item.promised_date or None)


def predict(corpus: Sequence[Labelled], classifier=None) -> list[Prediction]:
    from datetime import datetime
    classifier = classifier or LexicalIntent()
    out = []
    for item in corpus:
        at = ensure_ist(datetime.fromisoformat(item.message_at))
        p = parse(item.text, event_id="eval", customer_id="eval", message_at=at,
                  classifier=classifier).promise
        out.append(Prediction(
            item=item, predicted=p.intent,
            predicted_date=p.promised_at.date().isoformat() if p.promised_at else None))
    return out


def render(preds: Sequence[Prediction], console: Console, classifier_name: str) -> int:
    dev = [p for p in preds if p.item.split == "dev"]
    held = [p for p in preds if p.item.split == "held_out"]

    m = Table(box=box.SIMPLE_HEAVY, title=f"CONFUSION MATRIX  ({classifier_name}, "
                                          f"n={len(preds)})", title_style="bold",
              title_justify="left")
    m.add_column("actual \\ predicted", style="bold", no_wrap=True)
    for i in INTENTS:
        m.add_column(i.value[:7], justify="right")
    for actual in INTENTS:
        row = [actual.value]
        for pred in INTENTS:
            n = sum(1 for p in preds
                    if p.item.intent is actual and p.predicted is pred)
            row.append(f"[bold green]{n}[/]" if actual is pred and n
                       else (f"[red]{n}[/]" if n else "·"))
        m.add_row(*row)
    console.print(m)

    t = Table(box=box.SIMPLE, title="PER INTENT, with Wilson score intervals",
              title_style="bold", title_justify="left")
    for c in ("intent", "n", "precision", "95% CI", "recall", "95% CI"):
        t.add_column(c, justify="right" if c != "intent" else "left")
    for i in INTENTS:
        tp = sum(1 for p in preds if p.item.intent is i and p.predicted is i)
        pred_n = sum(1 for p in preds if p.predicted is i)
        act_n = sum(1 for p in preds if p.item.intent is i)
        plo, phi = wilson(tp, pred_n)
        rlo, rhi = wilson(tp, act_n)
        t.add_row(i.value, str(act_n),
                  f"{tp / pred_n:.2f}" if pred_n else "-",
                  f"[{plo:.2f}, {phi:.2f}]" if pred_n else "-",
                  f"{tp / act_n:.2f}" if act_n else "-",
                  f"[{rlo:.2f}, {rhi:.2f}]" if act_n else "-")
    console.print(t)

    def acc(rows):
        return sum(1 for p in rows if p.correct) / len(rows) if rows else 0.0

    console.print(
        f"  [bold]dev[/] (n={len(dev)}) {acc(dev):.2f}   "
        f"[bold]held-out[/] (n={len(held)}) {acc(held):.2f}   "
        f"[bold]gap[/] {acc(dev) - acc(held):+.2f}"
        f"   [dim]the gap is the number that matters; the first split was tuned on[/]")
    dated = [p for p in preds if p.item.promised_date]
    if dated:
        console.print(f"  [bold]date resolution[/] "
                      f"{sum(1 for p in dated if p.date_correct)}/{len(dated)} exact")
    console.print("")

    failures = [p for p in preds if not p.correct]
    console.print(f"  [bold]FAILURES[/]  [dim]printed by default, not behind a flag "
                  f"({len(failures)} of {len(preds)})[/]")
    for p in failures[:3]:
        console.print(f"    [red]{p.item.intent.value:8s} -> {p.predicted.value:8s}[/]  "
                      f"\"{p.item.text[:52]}\"")
    if not failures:
        console.print("    [dim](none -- at this corpus size that is a small-sample "
                      "result, not a solved problem)[/]")
    console.print("")
    return 0


def run_eval(path: Path | None = None) -> int:
    console = Console(width=100, highlight=False)
    try:
        corpus = load_corpus(path)
    except CorpusMissing as exc:
        console.print(f"\n[bold red]  reply corpus missing[/]\n")
        console.print(f"[dim]{exc}[/]")
        return 2
    return render(predict(corpus), console, LexicalIntent().name)
