"""Charts. One message each, and the message is in the title.

House style, applied once here so no chart can drift from it:
direct-labelled bars, no legend, sorted descending, no gridlines, no top or right
spine, 16pt+ ticks, an explicit font family, and `axes.unicode_minus=False` -- because
matplotlib's default minus sign is U+2212 and it renders as tofu in exactly the fonts
a laptop has when a panel is watching.
"""

from __future__ import annotations

import base64
import io
from typing import Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

INK = "#1a1a1a"
MUTED = "#8a8a8a"
GOOD = "#1f7a4d"
BAD = "#b3261e"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.unicode_minus": False,        # U+2212 is tofu in too many fonts
    "figure.dpi": 130,
    "savefig.dpi": 130,
    "axes.grid": False,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": MUTED,
    "text.color": INK,
    "axes.labelcolor": INK,
    "xtick.color": INK,
    "ytick.color": INK,
    "font.size": 16,
    "axes.titlesize": 17,
    "axes.titleweight": "bold",
    "figure.autolayout": True,
})


def _b64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def per_rail_lift(rows: Sequence[tuple[str, float, float, float]]) -> str:
    """rows = (rail, pct, lo_pct, hi_pct). Sorted descending, direct-labelled."""
    rows = sorted(rows, key=lambda r: -r[1])
    labels = [r[0] for r in rows]
    vals = [r[1] for r in rows]
    fig, ax = plt.subplots(figsize=(9, 4.2))
    colors = [GOOD if v > 0 else BAD for v in vals]
    bars = ax.barh(labels[::-1], vals[::-1], color=colors[::-1], height=0.6)
    ax.axvline(0, color=INK, lw=1.2)
    for bar, v in zip(bars, vals[::-1]):
        ax.text(v + (2.5 if v > 0 else -2.5), bar.get_y() + bar.get_height() / 2,
                f"{v:+.1f}%", va="center",
                ha="left" if v > 0 else "right", fontweight="bold",
                color=GOOD if v > 0 else BAD)
    ax.set_title("Arm C vs Arm B, per rail\nthe pool averages over four different incumbents")
    ax.set_xlabel("incremental lift in recovered rupees")
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels(labels[::-1])
    ax.set_xlim(min(vals) * 1.45, max(vals) * 1.45)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    return _b64(fig)


def price_of_the_gate(points: Sequence[tuple[str, float, int]]) -> str:
    """points = (arm label, recovered rupees, breaches). The one chart where the
    caption does as much work as the axes."""
    fig, ax = plt.subplots(figsize=(9, 5))
    for label, money, breaches in points:
        colour = BAD if breaches else GOOD
        ax.scatter(money, breaches, s=190, color=colour, zorder=3)
        ax.annotate(label, (money, breaches), textcoords="offset points",
                    xytext=(10, 10), fontsize=15, color=INK)
    ax.set_title("The price of the gate")
    ax.set_xlabel("recovered per seed (Rs)")
    ax.set_ylabel("breaches of encoded policy rules")
    ax.ticklabel_format(style="plain", axis="both")
    ticks = list(ax.get_xticks())
    ax.set_xticks(ticks)                       # fix the locator before relabelling
    ax.set_xticklabels([f"{int(t):,}" for t in ticks])
    return _b64(fig)


def breaches_by_rule(rows: Sequence[tuple[str, float]]) -> str:
    rows = sorted(rows, key=lambda r: -r[1])[:8]
    fig, ax = plt.subplots(figsize=(9, 4.4))
    bars = ax.barh([r[0] for r in rows][::-1], [r[1] for r in rows][::-1],
                   color=BAD, height=0.62)
    for bar, v in zip(bars, [r[1] for r in rows][::-1]):
        ax.text(v * 1.02, bar.get_y() + bar.get_height() / 2, f"{v:,.0f}",
                va="center", fontweight="bold", color=BAD)
    ax.set_title("Arm D: which encoded rules it breaches\nmy predicates, my population")
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="y", labelsize=13)
    return _b64(fig)


def crossover_chart(series: dict[str, Sequence[tuple[float, float, float, float]]]) -> str:
    """series[rail] = (organic_rate, pct, lo_pct, hi_pct)."""
    fig, ax = plt.subplots(figsize=(9, 5))
    for rail, pts in series.items():
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ax.plot(xs, ys, marker="o", lw=2.4, color=GOOD if "upi" in rail else MUTED)
        ax.fill_between(xs, [p[2] for p in pts], [p[3] for p in pts],
                        alpha=0.13, color=GOOD if "upi" in rail else MUTED)
        ax.annotate(rail, (xs[-1], ys[-1]), textcoords="offset points",
                    xytext=(8, 0), fontsize=14,
                    color=GOOD if "upi" in rail else MUTED)
    ax.axhline(0, color=INK, lw=1.4)
    ax.set_title("Where this stops beating Razorpay's own behaviour")
    ax.set_xlabel("organic recovery rate (the parameter everything turns on)")
    ax.set_ylabel("lift vs Arm B (%)")
    ax.set_xlim(min(p[0] for pts in series.values() for p in pts) - 0.02,
                max(p[0] for pts in series.values() for p in pts) + 0.09)
    return _b64(fig)
