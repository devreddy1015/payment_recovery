"""`make check-glyphs` -- fails if the demo would render tofu or break the grid.

A proportional fallback is nearly as bad as tofu: the 80-column frame that
docs/DEMO.md specifies stops lining up the moment one cell is a different width.
So this checks MONOSPACE coverage, not merely coverage.

VERIFIED ON THIS MACHINE (2026-08-30): U+0915 is covered only by FreeSans and
FreeSerif, both PROPORTIONAL. No monospace font on this box covers Devanagari.
This check is therefore RED until a Devanagari monospace font is installed, and
it is wired into `make demo` so it cannot be forgotten at 3am.
"""

from __future__ import annotations

import shutil
import subprocess

PROBES = {
    "U+20B9 rupee sign": "₹",
    "U+0915 DEVANAGARI KA": "क",
    "U+0966 DEVANAGARI ZERO": "०",
}
SUGGESTED = "sudo pacman -S noto-fonts-extra ttf-indic-otf   # then set the terminal to Adwaita Mono"


def _families(charset_hex: str, monospace: bool) -> set[str]:
    pattern = f":charset={charset_hex}" + (":spacing=100" if monospace else "")
    r = subprocess.run(["fc-list", pattern, "family"], capture_output=True, text=True)
    return {ln.split(",")[0].strip() for ln in r.stdout.splitlines() if ln.strip()}


def main() -> int:
    if not shutil.which("fc-list"):
        print("  ! fc-list not found; cannot verify fonts")
        return 1

    ok = True
    for label, ch in PROBES.items():
        cs = f"{ord(ch):x}"
        any_f, mono_f = _families(cs, False), _families(cs, True)
        if mono_f:
            mark, note = "ok  ", f"{len(mono_f)} monospace: {sorted(mono_f)[0]}"
        elif any_f:
            mark, note = "GRID", f"proportional only ({sorted(any_f)[0]}) -- breaks the 80-col frame"
            ok = False
        else:
            mark, note = "TOFU", "no font covers this codepoint"
            ok = False
        print(f"  [{mark}] {label:24s} {ch}   {note}")

    if not ok:
        print(f"\n  FAIL: the demo frame will not render correctly.\n        {SUGGESTED}")
    else:
        print("\n  All demo glyphs render in a monospace cell.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
