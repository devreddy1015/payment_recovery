"""`public/` -- the directory Vercel serves, and the guarantee that it is the same
thing `docs/` holds.

`public/` is the THIRD place a generated page lives (`out/`, `docs/`, `public/`). The
last time this repo let one fact live in two places -- the arm label maps in
`headline.py`, `scoreboard.py` and `report.py` -- the second copy is what broke
`make report`, silently, for a day. So these copies are checked byte-for-byte rather
than trusted, and a page edited in one place and not the other is a failing test
instead of a website that disagrees with the repo.

`vercel.json` is checked too, for the narrow thing that actually matters: that the
directory it publishes is the directory this code writes. A config and a script that
disagree about a path is the same defect class as two label maps.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser

import pytest

from src.ui.site import DOCS, PAGES, PUBLIC, ROOT

VERCEL = ROOT / "vercel.json"
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "source", "track", "wbr"}


def _built() -> None:
    if not PUBLIC.exists():
        pytest.fail("public/ is missing. Run `make site`; it is committed, because "
                    "Vercel runs no build for this project.")


@pytest.mark.parametrize("src,name", [(s, n) for s, n, *_ in PAGES])
def test_the_deployed_page_is_byte_identical_to_the_one_in_docs(src, name):
    _built()
    published, source = PUBLIC / name, DOCS / src
    assert published.exists(), f"{name} is missing from public/; run `make site`"
    assert published.read_bytes() == source.read_bytes(), (
        f"public/{name} has drifted from docs/{src}. Run `make site` -- the site must "
        f"not serve a page the repo does not contain.")


def test_the_index_links_only_to_pages_that_are_actually_published():
    """A dead link on the landing page is the first thing a reviewer clicks."""
    _built()
    index = (PUBLIC / "index.html").read_text(encoding="utf-8")
    hrefs = set(re.findall(r"class='card' href='([^']+)'", index))
    assert hrefs == {name for _, name, *_ in PAGES}, hrefs
    for href in hrefs:
        assert (PUBLIC / href).exists(), f"index links {href}, which is not published"


def test_the_index_is_well_formed():
    _built()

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
    parser.feed((PUBLIC / "index.html").read_text(encoding="utf-8"))
    assert parser.bad == [] and parser.stack == [], (parser.bad, parser.stack)


def test_the_site_makes_no_network_call_at_view_time():
    """Same claim the walkthrough makes, and the landing page repeats it in its own
    footer. A webfont or a CDN script would make both pages false."""
    _built()
    for page in PUBLIC.glob("*.html"):
        external = re.findall(r"(?:src|href)=[\"'](https?://[^\"']+)", page.read_text(
            encoding="utf-8", errors="ignore"))
        assert external == [], f"{page.name} reaches out to {external}"


def test_vercel_publishes_the_directory_this_code_writes():
    """The config and the generator must agree on the path, or the deploy serves an
    empty directory and the failure looks like a Vercel problem."""
    cfg = json.loads(VERCEL.read_text(encoding="utf-8"))
    assert cfg["outputDirectory"] == PUBLIC.name


def test_vercel_runs_no_build_step():
    """`requirements.txt` sits at the repo root, so a deploy that is allowed to guess
    could try to install matplotlib and shell out to pytest. Both commands are pinned
    empty, so the deploy is a file copy and cannot fail for a reason unrelated to the
    files."""
    cfg = json.loads(VERCEL.read_text(encoding="utf-8"))
    assert cfg["buildCommand"] == ""
    assert cfg["installCommand"] == ""
    assert cfg["framework"] is None


def test_the_deploy_does_not_upload_the_source_tree():
    """`vercel.json` already guarantees only `public/` is SERVED. This keeps the
    source out of the upload as well, so the deploy's file list matches what the site
    actually is.

    An explicit exclude list, not a `*` deny-all with re-includes: a deny-all can
    leave Vercel's Git integration seeing an empty project, and a clever ignore file
    is not worth a deploy that fails for a reason unrelated to the site. The cost of
    being explicit is this test, which fails if a new source directory is added and
    not excluded.
    """
    ignore = (ROOT / ".vercelignore").read_text(encoding="utf-8")
    excluded = {ln.strip().rstrip("/") for ln in ignore.splitlines()
                if ln.strip() and not ln.startswith("#")}
    assert "public" not in excluded, "the one directory that must ship"

    source_dirs = {p.name for p in ROOT.iterdir()
                   if p.is_dir() and (p / "__init__.py").exists()}
    assert source_dirs <= excluded, (
        f"source packages missing from .vercelignore: {sorted(source_dirs - excluded)}")
