"""Render the preview images shown in the theme picker.

Builds one sample deck with the same preamble the generator uses, applies each theme from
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
from deck_maker.generator import assemble_document, fit_frame  # noqa: E402

THEMES = ROOT / "frontend" / "src" / "lib" / "themes.json"
OUTPUT = ROOT / "frontend" / "public" / "theme-previews"
START, END = "% deck-theme:start", "% deck-theme:end"

PLAN = {"title": "Photosynthesis: From Light to Sugar", "subtitle": "How plants store energy"}
FRAMES = [
    r"""\begin{frame}[t]{The Light-Dependent Reactions}
\begin{itemize}
  \item \textbf{Thylakoid membranes} capture light with chlorophyll and pass electrons along a transport chain.
  \item \textbf{Water splitting} supplies electrons and releases oxygen as a by-product.
  \item \textbf{ATP and NADPH} carry the captured energy to the Calvin cycle.
\end{itemize}
\begin{block}{Definition}
Photosynthesis converts light energy into chemical energy stored in glucose.
\end{block}
\end{frame}""",
    r"""\begin{frame}[t]{Comparing the Two Stages}
\begin{tabular}{p{0.28\textwidth}p{0.28\textwidth}p{0.28\textwidth}}
\toprule
\textbf{Stage} & \textbf{Location} & \textbf{Output} \\
\midrule
Light reactions & Thylakoid & ATP, NADPH, O$_2$ \\
Calvin cycle & Stroma & G3P, then glucose \\
\bottomrule
\end{tabular}
\vspace{1em}
\begin{exampleblock}{Example}
A sunlit leaf fixes about three CO$_2$ molecules for each G3P it exports.
\end{exampleblock}
\end{frame}""",
]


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
    base = assemble_document(PLAN, [fit_frame(frame) for frame in FRAMES]).replace(r"\date{\today}", r"\date{Course presentation}")
    base = base.replace(r"\author{}", r"\author{A. Student}")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for old in OUTPUT.glob("*.png"):
        old.unlink()
    for theme in themes:
        pdf = compile_latex(apply_theme(base, theme["latex"]))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "deck.pdf"
            path.write_bytes(pdf)
            subprocess.run([pdftoppm, "-png", "-scale-to", "800", str(path), str(OUTPUT / theme["id"])], check=True)
        print("rendered", theme["id"])


if __name__ == "__main__":
    main()
