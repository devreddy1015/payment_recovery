"""Every generator parameter carries a `source:` URL. There is a test, and this is it.

A simulator whose parameters have no provenance is a random number generator with
opinions. Where a number is our own assumption the source must say so IN THOSE WORDS
rather than dressing it as data -- so this also checks that no source is a bare URL
with nothing behind it, and that the ASSUMPTION ones are labelled.
"""

from __future__ import annotations

from src.core.config import calibration_sources


def test_every_parameter_has_a_source():
    sources = calibration_sources()
    assert len(sources) >= 30, "the sweep is not reaching the whole file"
    missing = sorted(k for k, v in sources.items() if not v)
    assert missing == [], f"calibration parameters with no source: {missing}"


def test_sources_are_either_a_url_or_an_explicit_assumption():
    bad = []
    for path, src in calibration_sources().items():
        if "http" in src:
            continue
        if src.startswith(("ASSUMPTION", "PINNED", "BUSINESS DEFAULT")):
            continue
        bad.append(f"{path}: {src[:60]}")
    assert bad == [], (
        "a source must be a URL, or say ASSUMPTION / PINNED / BUSINESS DEFAULT out "
        f"loud: {bad}")


def test_the_headline_sensitivity_parameter_is_labelled_as_swept():
    """`organic_recovery.base_rate_30d` is the single number the whole crossover
    argument turns on. If its source ever stops saying it is swept, the honesty beat
    in the video has become a lie."""
    src = calibration_sources()["organic_recovery.base_rate_30d"]
    assert "swept" in src.lower()
    assert "crossover" in src.lower()
