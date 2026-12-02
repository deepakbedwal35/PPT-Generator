"""Render the preview images shown in the theme picker.

Renders the example deck (frontend/public/sample-deck.json) with the real renderer, applies each theme from
frontend/src/lib/themes.json, compiles it and saves slide PNGs to
frontend/public/theme-previews/<theme>-<n>.png. Re-run after changing themes.json:

    python scripts/render_theme_previews.py
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from deck_maker.compiler import compile_latex  # noqa: E402
from deck_maker.config import executable_path, load_environment  # noqa: E402
from deck_maker.content import normalize_content, render_deck  # noqa: E402

THEMES = ROOT / "frontend" / "src" / "lib" / "themes.json"
SAMPLE = ROOT / "frontend" / "public" / "sample-deck.json"
OUTPUT = ROOT / "frontend" / "public" / "theme-previews"
START, END = "% deck-theme:start", "% deck-theme:end"
PAGES = (1, 3, 5)  # title slide, bullets with a definition, table with an example


def apply_theme(latex: str, lines: list[str]) -> str:
    """Python mirror of applyTheme() in frontend/src/lib/applyTheme.js (used only for previews)."""
    head, sep, body = latex.partition(r"\begin{document}")
    head = re.sub(rf"{re.escape(START)}.*?{re.escape(END)}\n?", "", head, flags=re.S)
    head = re.sub(r"^[ \t]*\\use(?:|color|font|inner|outer)theme(?:\[[^\]]*\])?\{[^}]*\}[ \t]*\n?", "", head, flags=re.M)
    block = "\n".join([START, *lines, END]) + "\n"
    head = re.sub(r"(\\documentclass(?:\[[^\]]*\])?\{[^}]*\}[^\n]*\n)", lambda m: m.group(1) + block, head, count=1)
    return head + sep + body


def main() -> None:
    load_environment()
    pdftoppm = executable_path("PDFTOPPM_PATH", "pdftoppm")
    if not pdftoppm:
        sys.exit("Install Poppler (pdftoppm) first.")
    themes = json.loads(THEMES.read_text(encoding="utf-8"))
    base = render_deck(normalize_content(json.loads(SAMPLE.read_text(encoding="utf-8"))))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for old in OUTPUT.glob("*.png"):
        old.unlink()
    for theme in themes:
        pdf = compile_latex(apply_theme(base, theme["latex"]))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "deck.pdf"
            path.write_bytes(pdf)
            for number, page in enumerate(PAGES, 1):
                target = OUTPUT / f"{theme['id']}-{number}"
                subprocess.run(
                    [pdftoppm, "-png", "-singlefile", "-f", str(page), "-l", str(page), "-scale-to", "800", str(path), str(target)],
                    check=True,
                )
        print("rendered", theme["id"])


if __name__ == "__main__":
    main()
