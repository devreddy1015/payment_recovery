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
from matplotlib.ticker import MaxNLocator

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


def _arm_id(label: str) -> str:
    """`"B' volume-matched to C"` -> `"B'"`. The leading token of every arm label is
    its id, which is what the axes need; the rest is what the table beside the chart
    is for."""
    return label.split()[0]


def price_figure(points: Sequence[tuple[str, float, int]]):
    """points = (arm label, recovered rupees, breaches). The one chart where the
    caption does as much work as the axes.

    Three things here depart from the house style at the top of this file, and all
    three are the same reason: four of the five arms sit ON zero breaches, and two of
    them (B and C) land about 36,000 rupees apart on an axis 1.6 million wide. That is
    under 3% of the width, so full labels printed at the point collide into each other
    no matter how they are nudged -- the rendered chart read
    `B' volume-CBGRotchodpAryC default`, which is worse than no label at all.

      * Short arm ids at the markers, not full labels. Still direct-labelled, which is
        the part of the style that matters; the full names are in the `Per arm` table
        immediately above this chart in the report.
      * Sideways stagger for points that are close on x, so two ids never overlap.
        Sideways rather than up/down because the crowded points sit ON zero, so a
        label nudged downwards lands on the x-axis and collides with a tick.
      * No axes title, because `report.py` already prints `The price of the gate` as
        the section heading directly above the image and the chart was repeating it
        verbatim.
    """
    fig, ax = plt.subplots(figsize=(9, 5))
    ordered = sorted(points, key=lambda p: p[1])
    span = max((p[1] for p in ordered), default=1) - min((p[1] for p in ordered), default=0)
    near = span * 0.08 if span else 1.0        # closer than this on x and they collide

    # Group points that are crowded on x, then spread each group's labels sideways.
    # Sideways and not up/down: every crowded point here sits ON zero breaches, so a
    # staggered-down label lands on the x-axis and collides with a tick instead of
    # with its neighbour, which is not an improvement.
    groups: list[list[tuple[str, float, int]]] = []
    for point in ordered:
        if groups and (point[1] - groups[-1][-1][1]) < near:
            groups[-1].append(point)
        else:
            groups.append([point])

    for group in groups:
        for i, (label, money, breaches) in enumerate(group):
            ax.scatter(money, breaches, s=190, color=BAD if breaches else GOOD, zorder=3)
            nudge = (i - (len(group) - 1) / 2) * 30 if len(group) > 1 else 0
            ax.annotate(_arm_id(label), (money, breaches), textcoords="offset points",
                        xytext=(nudge, 17), ha="center",
                        fontsize=15, fontweight="bold", color=INK)

    ax.set_xlabel("recovered per seed (Rs lakh)")
    ax.set_ylabel("breaches of encoded policy rules")
    ax.ticklabel_format(style="plain", axis="both")

    # Lakhs, not full rupees. Eight labels of `1,800,000` do not fit across nine
    # inches at 16pt and matplotlib overlaps them silently rather than dropping any.
    ax.xaxis.set_major_locator(MaxNLocator(nbins=6, prune=None))
    ticks = list(ax.get_xticks())
    ax.set_xticks(ticks)                       # fix the locator before relabelling
    ax.set_xticklabels([f"{t / 1e5:,.0f}L" for t in ticks])

    # Headroom so the zero-breach markers are not clipped by the axis line, and so the
    # topmost label has somewhere to sit.
    # `or 1` because a run in which NOTHING breaches is the outcome this whole repo is
    # arguing for, and it must not be the one that renders a degenerate axis.
    top = max([p[2] for p in points], default=0) or 1
    ax.set_ylim(-top * 0.06, top * 1.2)
    return fig


def price_of_the_gate(points: Sequence[tuple[str, float, int]]) -> str:
    """The b64 PNG. Split from `price_figure` so `tests/unit/test_charts.py` can
    measure the rendered label boxes -- `_b64` closes the figure, so there is no way
    to inspect one otherwise, and "the labels do not overlap" is not a claim a human
    should be re-checking by eye on every rebuild."""
    return _b64(price_figure(points))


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
