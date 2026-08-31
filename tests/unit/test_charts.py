"""The one chart whose labels a reader has to be able to tell apart.

`price_of_the_gate` plots five arms, four of which sit ON zero breaches, and two of
those (B and C) land about 36,000 rupees apart on an axis 1.6 million wide. Rendered
with full labels centred on each marker, the result read:

    B' volume-CBGRotchodpAryC default

which is three labels drawn on top of each other. Nothing caught it, because the
chart is a base64 PNG inside a generated HTML file and the only check it had ever
had was me looking at it.

So this measures. It renders the figure and compares the actual bounding boxes of the
drawn text, which is the only form of the claim that survives someone adding a sixth
arm or renaming one.

Not covered: the other three charts. `crossover_chart` annotates at line ends and
could collide the same way if two rails converged; it has not, and I would rather say
so than write a test I have not seen fail.
"""

from __future__ import annotations

import base64
import warnings

import pytest

from src.eval import charts

#: The real shape of the problem: A far left, B' mid, C and B nearly on top of each
#: other, D alone in the corner. Values are the generated 30-seed run, rounded.
POINTS = [
    ("A  no intervention (control)", 413_029.0, 0),
    ("B  Razorpay default (per rail)", 1_285_520.0, 0),
    ("B' volume-matched to C", 981_532.0, 0),
    ("C  Control Arm", 1_249_644.0, 0),
    ("D  gate removed", 1_664_478.0, 6_371),
]


def _drawn(points=POINTS):
    """Render, then hand back the annotations with their true pixel boxes."""
    fig = charts.price_figure(points)
    fig.canvas.draw()                       # extents are meaningless before a draw
    ax = fig.axes[0]
    out = [(a.get_text(), a.get_window_extent(fig.canvas.get_renderer()))
           for a in ax.texts]
    return fig, ax, out


def test_no_two_labels_overlap():
    """THE test. Everything else in this file is a supporting check."""
    fig, _, drawn = _drawn()
    try:
        collisions = [
            (a[0], b[0])
            for i, a in enumerate(drawn) for b in drawn[i + 1:]
            if a[1].overlaps(b[1])
        ]
        assert collisions == [], f"labels drawn on top of each other: {collisions}"
    finally:
        charts.plt.close(fig)


def test_every_point_is_labelled_exactly_once():
    fig, _, drawn = _drawn()
    try:
        assert sorted(t for t, _ in drawn) == sorted(
            charts._arm_id(label) for label, _, _ in POINTS)
    finally:
        charts.plt.close(fig)


def test_the_labels_are_arm_ids_not_full_names():
    """A full arm label is up to 30 characters. Five of those on one axis is the bug
    this file exists for; the names live in the `Per arm` table above the chart."""
    fig, _, drawn = _drawn()
    try:
        for text, _ in drawn:
            assert len(text) <= 3, f"{text!r} is a name, not an id"
            assert " " not in text
    finally:
        charts.plt.close(fig)


def test_the_chart_does_not_repeat_the_heading_the_report_already_prints():
    """`report.py` renders `<h2>The price of the gate</h2>` directly above this image.
    The chart used to set the identical string as its axes title, so the phrase
    appeared twice, six millimetres apart."""
    fig, ax, _ = _drawn()
    try:
        assert ax.get_title() == ""
    finally:
        charts.plt.close(fig)


def test_the_x_axis_is_readable_at_nine_inches_wide():
    """Eight ticks of `1,800,000` at 16pt do not fit across the figure, and matplotlib
    overlaps them silently rather than dropping any. Lakhs, and fewer of them."""
    fig, ax, _ = _drawn()
    try:
        labels = [t.get_text() for t in ax.get_xticklabels()]
        assert labels, "no tick labels"
        assert all(len(t) <= 4 for t in labels), labels
        assert all(t.endswith("L") for t in labels), labels
        assert len(labels) <= 8, labels
        assert "lakh" in ax.get_xlabel()
    finally:
        charts.plt.close(fig)


def test_nothing_is_clipped_out_of_the_axes():
    """The first fix staggered a crowded label downwards, which put `B` underneath the
    x-axis line and on top of a tick. Every marker and every label must sit inside."""
    fig, ax, drawn = _drawn()
    try:
        box = ax.get_window_extent(fig.canvas.get_renderer())
        for text, extent in drawn:
            assert extent.y0 >= box.y0, f"{text!r} is below the axes"
            assert extent.y1 <= box.y1 + 1, f"{text!r} is above the axes"
    finally:
        charts.plt.close(fig)


@pytest.mark.parametrize("n", [1, 2, 5])
def test_it_survives_an_arm_being_added_or_removed(n):
    """The label placement is computed, not hand-tuned to today's five arms."""
    fig, _, drawn = _drawn(POINTS[:n])
    try:
        assert len(drawn) == n
    finally:
        charts.plt.close(fig)


def test_a_run_where_nothing_breaches_still_renders():
    """The outcome this repo argues for is every arm at zero. That is exactly the
    input that made `set_ylim(-0, 0)` singular, so the ideal case was the one that
    warned."""
    clean = [(label, money, 0) for label, money, _ in POINTS]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        fig = charts.price_figure(clean)
    charts.plt.close(fig)


def test_it_still_returns_a_png():
    png = base64.b64decode(charts.price_of_the_gate(POINTS))
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
