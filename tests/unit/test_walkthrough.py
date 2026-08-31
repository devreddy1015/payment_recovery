"""`make walkthrough` -- the page, and the guarantee that it is not stale.

The committed `docs/walkthrough.html` exists so a reviewer can see the CLI without a
Python environment. That makes it a build artifact, and this repo has already learned
what an unchecked build artifact is worth: `make report` was broken for a day in
August while the committed `report.html` opened perfectly, because opening is not
evidence that the code which built it still works (BREAKAGE.md, 2026-08-30).

So the page is diffed, not admired. Every exhibit is re-rendered here and compared
against the text carried in the committed page. A renderer that changes without
`make walkthrough` being re-run turns this file red, which is the only mechanism that
makes the page's own claim -- *"captured from the same renderer the CLI calls"* --
true tomorrow as well as today.

The width check renders at 200 columns and asserts 80, for the reason
`test_try_frame.py` gives: rendering at 80 and asserting 80 cannot fail, because rich
has already wrapped everything to the console width.
"""

from __future__ import annotations

import io
import re

import pytest
from rich.console import Console

from src.ui.explain import WIDTH
from src.ui.walkthrough import (CASES, COMMITTED, RESULTS, capture, exhibits,
                                frames_from_page)

EXHIBITS = {e.id: e for e in exhibits()}
FAST = sorted(i for i, e in EXHIBITS.items() if not e.slow)
SLOW = sorted(i for i, e in EXHIBITS.items() if e.slow)


def _committed() -> dict[str, str]:
    assert COMMITTED.exists(), (
        f"{COMMITTED.name} is missing. Run `make walkthrough`; the committed page is "
        f"part of the deliverable, not a local build output.")
    return frames_from_page(COMMITTED.read_text(encoding="utf-8"))


def test_the_page_shows_every_case_in_the_pack():
    """A case added to the fixture directory and not to the page is an untested demo
    surface -- the same hole `test_try_frame.py` exists to close, one layer out."""
    on_disk = {p.stem for p in CASES.glob("*.json")
               if not p.name.endswith(".context.json")}
    on_page = {e.id for e in EXHIBITS.values() if e.group == "cases"}
    assert on_page == on_disk


def test_every_exhibit_names_the_demo_beat_it_belongs_to():
    """The page is the video's running order, not an arbitrary tour. An exhibit with
    no beat is a frame nobody decided to show."""
    assert all(e.beat for e in EXHIBITS.values())
    assert all(e.notice for e in EXHIBITS.values())


def _at(eid: str, width: int) -> str:
    console = Console(width=width, file=io.StringIO(), record=True,
                      force_terminal=False, highlight=False, soft_wrap=False)
    EXHIBITS[eid].render(console)
    return console.export_text()


@pytest.mark.parametrize("eid", [i for i in FAST if EXHIBITS[i].authored])
def test_every_authored_exhibit_fits_unwrapped(eid):
    """Rendered at 200 and asserted at its declared width, for the reason
    `test_try_frame.py` gives: rendering at 80 and asserting 80 cannot fail, because
    rich has already wrapped everything to the console width. This is the check that
    found an absolute path, and three prose lines two to twenty columns too long, in
    renderers no test had ever imported."""
    ex = EXHIBITS[eid]
    over = [(i, len(ln)) for i, ln in enumerate(_at(eid, 200).split("\n"))
            if len(ln.rstrip()) > ex.width]
    assert over == [], f"{eid}: lines over {ex.width} columns: {over}"


@pytest.mark.parametrize("eid", FAST)
def test_no_exhibit_overflows_its_own_frame(eid):
    """Weaker, and applies to every exhibit including the unauthored one: whatever
    rich did at the real width, nothing may stick out past it. An unbreakable token --
    a long URL, a base64 blob -- fails here even where wrapping is allowed."""
    ex = EXHIBITS[eid]
    over = [(i, len(ln)) for i, ln in enumerate(_at(eid, ex.width).split("\n"))
            if len(ln.rstrip()) > ex.width]
    assert over == [], f"{eid}: lines past the frame edge: {over}"


def test_the_only_unauthored_frame_is_the_one_printing_real_message_bodies():
    """`make outreach` prints whole SMS bodies, which are 150 characters because an
    SMS is 150 characters. Every other frame chooses its own line lengths and has no
    excuse. Pinned so that exempting a second frame has to be a deliberate edit."""
    unauthored = {i for i, e in EXHIBITS.items() if not e.authored}
    assert unauthored == {"outreach"}, unauthored


def test_only_prove_departs_from_the_eighty_column_grid():
    """docs/DEMO.md fixes the terminal at 80 columns and says that where the frame and
    the CLI disagree, the CLI is wrong. `src/ui/prove.py` renders at 100, so today the
    CLI and the spec disagree. This test does not pretend otherwise -- it pins the
    exception so that widening a second frame has to be a deliberate edit here, and so
    that the disagreement stays visible until someone decides which one gives way.
    """
    wide = {i: e.width for i, e in EXHIBITS.items() if e.width != WIDTH}
    assert wide == {"prove": 100}, wide


@pytest.mark.parametrize("eid", FAST)
def test_the_committed_page_matches_a_fresh_render(eid):
    """THE test in this file. Everything else is a supporting check."""
    committed = _committed()
    assert eid in committed, f"{eid} is missing from the committed page"
    fresh, _ = capture(EXHIBITS[eid])
    assert committed[eid] == fresh, (
        f"{eid} on the committed page is stale. Run `make walkthrough` and commit "
        f"the result -- the page is not allowed to disagree with the CLI.")


@pytest.mark.slow
def test_the_committed_prove_panel_matches_a_fresh_render():
    """Separated only because `make prove` shells out to pytest once per invariant.
    It is marked slow, not skipped: the guarantee table is the exhibit a reviewer is
    most likely to take at face value, so it is the last one that may go stale."""
    committed = _committed()
    for eid in SLOW:
        assert eid in committed, f"{eid} is missing from the committed page"
        fresh, _ = capture(EXHIBITS[eid])
        assert committed[eid] == fresh, f"{eid} is stale; run `make walkthrough`"


def test_the_page_makes_no_network_call_at_view_time():
    """The masthead says `0 network calls at view time`. This is that claim.

    A webfont or a CDN script would make the page quietly false about itself and
    would stop it opening on a machine with no network, which is the one situation
    a committed copy exists for.
    """
    page = COMMITTED.read_text(encoding="utf-8")
    external = re.findall(r"(?:src|href)=[\"'](https?://[^\"']+)", page)
    assert external == [], f"page reaches out to {external}"
    assert "0 network calls at view time" in page


def test_the_headline_is_read_from_the_generated_results_file():
    """One source for the number. Recomputing it here would be a second copy, which
    is the defect class that broke `make report`."""
    page = COMMITTED.read_text(encoding="utf-8")
    results = RESULTS.read_text(encoding="utf-8")
    pooled = re.search(r"\| \*\*pooled\*\* \| \*\*([-+][\d.]+)%\*\*", results)
    assert pooled, "RESULTS.md no longer carries a pooled row"
    assert pooled.group(1) in page, (
        "the page's headline table disagrees with docs/RESULTS.md; "
        "run `make results` then `make walkthrough`")


def test_the_page_keeps_the_losing_rail_on_screen():
    """`card_subscription` is where this system loses, by 46%. A walkthrough that
    quietly dropped it would be the exact failure the honesty beat exists to prevent."""
    page = COMMITTED.read_text(encoding="utf-8")
    assert "card_subscription" in page
    assert "-46.0%" in page or "&minus;46.0%" in page


# --------------------------------------------------------------------------- #
# The page as a document. A generated artifact nobody parses is a generated
# artifact that silently stops rendering.
# --------------------------------------------------------------------------- #

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "source", "track", "wbr"}


def test_the_page_is_well_formed():
    """Built by string concatenation, so nothing else would catch an unclosed tag."""
    from html.parser import HTMLParser

    class Check(HTMLParser):
        def __init__(self):
            super().__init__()
            self.stack: list[str] = []
            self.bad: list[str] = []

        def handle_starttag(self, tag, attrs):
            if tag not in VOID:
                self.stack.append(tag)

        def handle_endtag(self, tag):
            if not self.stack:
                self.bad.append(f"stray </{tag}>")
            elif self.stack[-1] != tag:
                self.bad.append(f"</{tag}> closes <{self.stack[-1]}>")
            else:
                self.stack.pop()

    parser = Check()
    parser.feed(COMMITTED.read_text(encoding="utf-8"))
    assert parser.bad == [], parser.bad
    assert parser.stack == [], f"unclosed: {parser.stack}"


def _css() -> str:
    return COMMITTED.read_text(encoding="utf-8").split("<style>", 1)[1].split("</style>", 1)[0]


def test_every_colour_resolves_without_a_media_query():
    """The classic unreadable-artifact bug: a token defined ONLY inside
    `prefers-color-scheme: dark` is undefined for a viewer whose OS says light, and
    the page renders one theme's text on the other theme's ground. Every token must
    exist on the bare `:root`; the media block may only REDEFINE."""
    css = _css()
    bare = css.split("@media", 1)[0]
    defined = set(re.findall(r"(--[\w-]+)\s*:", bare))
    used = set(re.findall(r"var\((--[\w-]+)", css))
    assert used <= defined, f"defined only behind a media query: {sorted(used - defined)}"
    assert "background:var(--paper)" in css, (
        "body must paint its own background; a transparent body borrows the host's")


def test_the_two_dark_paths_define_the_same_tokens():
    """A viewer on system-dark gets the media query; a viewer who explicitly chose
    dark gets the attribute selector. If the two disagree, one of those viewers sees a
    half-swapped palette."""
    css = _css()
    media = re.search(r"@media \(prefers-color-scheme:dark\)\{(.*?)\n\}", css, re.S)
    attr = re.search(r':root\[data-theme="dark"\]\{(.*?)\}', css, re.S)
    assert media and attr
    a = set(re.findall(r"(--[\w-]+)\s*:", media.group(1)))
    b = set(re.findall(r"(--[\w-]+)\s*:", attr.group(1)))
    assert a == b, f"only one dark path defines: {sorted(a ^ b)}"


def test_every_case_tab_points_at_a_pane_that_exists():
    page = COMMITTED.read_text(encoding="utf-8")
    targets = set(re.findall(r"data-target='pane-([^']+)'", page))
    panes = set(re.findall(r"id='pane-([^']+)'", page))
    assert targets <= panes, f"tabs with no pane: {sorted(targets - panes)}"
    assert len(targets) == len([e for e in EXHIBITS.values() if e.group == "cases"])
