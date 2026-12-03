"""Diagrams drawn by the model: it writes TikZ, which is checked, compiled on its own and turned into a PNG.

A diagram becomes an ordinary picture file (imgN.png), so slides, previews and the PowerPoint
export treat it like any other image, and the deck itself never contains model-written TeX.

The TikZ is compiled only when every command in it is on an allow-list (drawing, text styling
and amsmath symbols). Commands that read or write files or redefine TeX are therefore never run.
"""

from __future__ import annotations

from http import HTTPStatus
import os
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Callable

from deck_maker.compiler import compile_overleaf, run_pdflatex
from deck_maker.config import executable_path
from deck_maker.content import _MATH_COMMANDS, render_block
from deck_maker.exceptions import AppError

MAX_CODE = 6000
COMPILE_TIMEOUT = 45.0
LIBRARIES = "arrows.meta,positioning,shapes.geometric,shapes.misc,calc,fit,backgrounds"

_TIKZ_COMMANDS = frozenset("""
node draw fill filldraw path coordinate foreach shade shadedraw clip pic tikzset begin end
textbf textit textsc emph underline textcolor color textsuperscript textsubscript
tiny scriptsize footnotesize small normalsize large Large LARGE huge bfseries itshape sffamily rmfamily ttfamily
centering raggedright par newline linebreak hspace vspace ldots
""".split()) | _MATH_COMMANDS
_ENVIRONMENTS = frozenset({"tikzpicture", "scope"})
_COMMAND = re.compile(r"\\([A-Za-z]+)|\\(.)", re.S)
_SYMBOLS = set(",;:! {}|\\&%#_$")
_FOREACH_VARS = re.compile(r"\\foreach\s*((?:\\[A-Za-z]+\s*/?\s*)+)\s*(?:\[[^\]]*\]\s*)?in")

INSTRUCTIONS = r"""You draw clear, simple diagrams for academic lecture slides using TikZ.

OUTPUT: only one \begin{tikzpicture} ... \end{tikzpicture} block. No preamble, no \usepackage, no
\documentclass, no explanation, no Markdown fences.

ALLOWED
- \node, \draw, \fill, \filldraw, \path, \coordinate, \foreach, \tikzset, the scope environment.
- Libraries already loaded: arrows.meta, positioning, shapes.geometric, shapes.misc, calc, fit, backgrounds.
- Text styling: \textbf, \textit, \small, \footnotesize, \scriptsize, \\ for line breaks inside nodes
  that set align=center. Math in $...$ with standard amsmath symbols.
- Colors: named colors (blue, red, green, orange, gray, black, white, cyan, teal, violet) and mixes like blue!20.

FORBIDDEN (the diagram is rejected): \def, \newcommand, \let, \pgfmathsetmacro, \input, \include,
\usetikzlibrary, \usepackage, \includegraphics, pgfplots, plot file, any other command.

FOLLOW THIS PATTERN (change the labels, number of nodes and layout to fit the subject):
\begin{tikzpicture}[node distance=0.7cm and 1.2cm,
  box/.style={rectangle, rounded corners, draw=blue!60, fill=blue!10, align=center, text width=3cm, font=\small},
  arrow/.style={-{Stealth}, thick}]
\node[box] (a) {First step};
\node[box, below=of a] (b) {Second step\\short detail};
\node[box, below=of b] (c) {Third step};
\draw[arrow] (a) -- (b);
\draw[arrow] (b) -- (c);
\end{tikzpicture}
- Never use "every node/.style" and never let a style refer to itself (box/.style={box,...} loops forever).

STYLE
- Node syntax: \node[box, below=of a] (b) {Text}; (options in brackets first, then the name in
  parentheses, then the label). Define every node before drawing arrows to it.
- 3 to 9 nodes. Short labels (1-4 words; a node may have two lines). Use positioning
  (right=of, below=of) with node distance about 1cm and 1.6cm, and arrows -{Stealth}.
- Rounded rectangles with a light fill (e.g. fill=blue!10, draw=blue!60) and black text.
- Write chemical formulas and units as upright text: H\textsubscript{2}O, CO\textsubscript{2}; use $...$
  only for real math.
- Keep labels clear of arrows: put edge labels with node[above] or node[right] and enough distance.
- The diagram is shown in a narrow column beside the slide text: keep it compact and roughly square
  or taller than wide (about 7cm wide and 6-9cm tall), at most 2-3 nodes per row. Prefer top-to-bottom
  flows (below=of) or a 2x2 cycle over one long horizontal row. No titles or captions: the slide has its own title.
- Show the real structure of the subject (steps, cycle, hierarchy, parts, inputs and outputs) with
  correct facts. Never invent data.
"""


class DiagramError(Exception):
    """The model's TikZ could not be used; the message is fed back to it on retry."""


def diagrams_available() -> bool:
    """A diagram needs an AI model, a LaTeX compiler and Poppler to turn the PDF into a PNG."""
    llm = bool(os.getenv("GEMINI_API_KEY") or os.getenv("GROQ_API_KEY"))
    compiler = bool(executable_path("LATEX_COMMAND", "pdflatex") or os.getenv("OVERLEAF_CLSI_URL"))
    return llm and compiler and bool(executable_path("PDFTOPPM_PATH", "pdftoppm"))


def extract_tikz(text: str) -> str:
    """The tikzpicture block from the model's answer, with comments removed."""
    match = re.search(r"\\begin\{tikzpicture\}.*\\end\{tikzpicture\}", text, re.S)
    if not match:
        raise DiagramError("The answer had no \\begin{tikzpicture} ... \\end{tikzpicture} block.")
    code = re.sub(r"(?<!\\)%[^\n]*", "", match.group(0))
    return "\n".join(line.rstrip() for line in code.splitlines() if line.strip())


def check_tikz(code: str) -> None:
    """Raise DiagramError unless the code uses only allowed commands and environments."""
    if len(code) > MAX_CODE:
        raise DiagramError(f"The diagram is too long ({len(code)} characters, at most {MAX_CODE}). Simplify it.")
    if "^^" in code:
        raise DiagramError("The sequence ^^ is not allowed.")
    if re.search(r"\bplot\s*(?:\[[^\]]*\]\s*)?file\b", code):
        raise DiagramError("plot file is not allowed.")
    loop_vars = {
        name for group in _FOREACH_VARS.findall(code) for name in re.findall(r"\\([A-Za-z]+)", group)
    }
    unknown = set()
    for name, symbol in _COMMAND.findall(code):
        if name and name not in _TIKZ_COMMANDS and name not in loop_vars:
            unknown.add("\\" + name)
        if symbol and symbol not in _SYMBOLS:
            unknown.add("\\" + symbol)
    if unknown:
        raise DiagramError("These commands are not allowed: " + ", ".join(sorted(unknown)) + ".")
    for env in re.findall(r"\\(?:begin|end)\s*\{([^{}]*)\}", code):
        if env not in _ENVIRONMENTS:
            raise DiagramError(f"The environment {env} is not allowed; use only tikzpicture and scope.")
    if len(re.findall(r"\\begin\b", code)) != len(re.findall(r"\\end\b", code)):
        raise DiagramError("Every \\begin needs a matching \\end.")


def diagram_document(code: str) -> str:
    """A one-page document whose page is cropped to the diagram (no extra packages needed)."""
    return "\n".join([
        r"\documentclass{article}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage{lmodern}",
        r"\usepackage{amsmath,amssymb}",
        r"\usepackage{tikz}",
        rf"\usetikzlibrary{{{LIBRARIES}}}",
        r"\renewcommand{\familydefault}{\sfdefault}",  # Beamer slides use sans-serif text
        r"\pagestyle{empty}",
        r"\begin{document}",
        r"\newsavebox{\diagrambox}",
        r"\savebox{\diagrambox}{%",
        code + "%",
        "}",
        r"\pdfpagewidth=\dimexpr\wd\diagrambox+16pt\relax",
        r"\pdfpageheight=\dimexpr\ht\diagrambox+\dp\diagrambox+16pt\relax",
        r"\pdfhorigin=8pt",
        r"\pdfvorigin=8pt",
        r"\hoffset=0pt \voffset=0pt \oddsidemargin=0pt \topmargin=0pt \headheight=0pt \headsep=0pt",
        r"\topskip=0pt \parindent=0pt",
        r"\noindent\usebox{\diagrambox}",
        r"\end{document}",
        "",
    ])


def _compile(code: str) -> bytes:
    document = diagram_document(code)
    try:
        if executable_path("LATEX_COMMAND", "pdflatex"):
            return run_pdflatex(document, passes=1, timeout=COMPILE_TIMEOUT)
        return compile_overleaf(document)
    except AppError as error:
        if error.status == HTTPStatus.UNPROCESSABLE_ENTITY:
            raise DiagramError(error.message.replace("Beamer compilation", "Compilation")) from error
        raise


def pdf_to_png(pdf: bytes, width: int = 1600) -> bytes:
    """First page of a PDF as a PNG, scaled to `width` pixels wide."""
    poppler = executable_path("PDFTOPPM_PATH", "pdftoppm")
    if not poppler:
        raise AppError(HTTPStatus.SERVICE_UNAVAILABLE, "Install Poppler or set PDFTOPPM_PATH to draw diagrams.")
    with tempfile.TemporaryDirectory(prefix="deck-diagram-") as directory:
        folder = Path(directory)
        (folder / "diagram.pdf").write_bytes(pdf)
        try:
            subprocess.run(
                [poppler, "-png", "-singlefile", "-f", "1", "-l", "1", "-scale-to-x", str(width), "-scale-to-y", "-1",
                 str(folder / "diagram.pdf"), str(folder / "diagram")],
                capture_output=True, check=True, timeout=30,
            )
            return (folder / "diagram.png").read_bytes()
        except (subprocess.SubprocessError, OSError) as error:
            raise AppError(HTTPStatus.UNPROCESSABLE_ENTITY, "Could not turn the diagram into a picture.") from error


def slide_summary(slide: dict | None) -> str:
    """The slide's title and text, for the model to draw from."""
    if not isinstance(slide, dict):
        return ""
    lines = [f"Slide title: {slide.get('title', '')}"]
    for block in slide.get("blocks") or []:
        try:
            lines.append(re.sub(r"\\[A-Za-z]+\*?|[{}]", " ", render_block(block)))
        except (KeyError, TypeError):
            continue
    return re.sub(r"[ \t]+", " ", "\n".join(lines))[:3000]


def _first_problem(message: str) -> str:
    """The most useful line of an error: the TeX error line when there is one."""
    lines = [line.strip() for line in message.splitlines() if line.strip()]
    tex = next((line for line in lines if line.startswith("!") or re.match(r"\S*:\d+:\s", line)), None)
    return (tex or (lines[-1] if lines else "unknown error"))[:200]


def generate_diagram(
    description: str, slide_text: str, deck_title: str, call: Callable[..., str]
) -> tuple[bytes, str]:
    """Ask the model for a TikZ diagram and return (PNG bytes, TikZ code).

    One retry is made with the checker's or compiler's error. Raises AppError when both fail."""
    description = " ".join(description.split())[:500]
    if not description and not slide_text.strip():
        raise AppError(HTTPStatus.BAD_REQUEST, "Describe the diagram you want.")
    user = (
        f"Presentation: {deck_title}\n\n{slide_text}\n\n"
        f"Diagram to draw: {description or 'the clearest diagram of this slide'}"
    )
    prompt = user
    last_error = ""
    for _attempt in range(2):
        answer = call(INSTRUCTIONS, prompt, max_tokens=4000, temperature=0.3)
        try:
            code = extract_tikz(answer)
            check_tikz(code)
            return pdf_to_png(_compile(code)), code
        except DiagramError as error:
            last_error = str(error)[:1500]
            failed = re.search(r"\\begin\{tikzpicture\}.*\\end\{tikzpicture\}", answer, re.S)
            prompt = (
                f"{user}\n\nYour previous diagram:\n{failed.group(0)[:MAX_CODE] if failed else answer[:2000]}\n\n"
                f"It failed with this error:\n{_first_problem(last_error)}\n\n"
                "Fix the error and return the corrected diagram, following the pattern and every rule."
            )
    raise AppError(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "The diagram could not be drawn. Try a simpler description. (" + _first_problem(last_error) + ")",
    )
