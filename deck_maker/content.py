"""Slide content: the editable form of a deck, and the only place LaTeX is written.

The model writes slide *content* as JSON and people edit that same content in the web app;
neither ever sees LaTeX. `render_deck` turns content into a Beamer document.

Content shape (all text is plain text; **double asterisks** mark bold and $...$ marks math):

    {
      "title": str, "subtitle": str,
      "titlePage": {"presenters": str (one per line), "course": str, "guide": str,
                    "department": str, "institution": str, "date": str, "basedOn": str},
      "slides": [{
        "title": str,
        "blocks": [
          {"type": "bullets" | "numbered", "items": [{"text": str, "children": [str]}]},
          {"type": "text", "text": str},
          {"type": "box", "style": "definition" | "example" | "alert", "title": str, "text": str},
          {"type": "table", "header": [str], "rows": [[str]]},
          {"type": "equation", "latex": str}
        ],
        "image": {"name": "img3", "query": str, "credit": str} | null,
                 # query: what the picture shows (a search phrase or a diagram description);
                 # credit: author and license, printed small under the picture ("" for none)
        "source": str   # e.g. "pp. 3–5", shown as a small source line
      }]
    }
"""

from __future__ import annotations

from http import HTTPStatus
import logging
import re

from deck_maker.config import MAX_SLIDES
from deck_maker.exceptions import AppError

log = logging.getLogger("deck.content")

LIMITS = {
    "title": 200,
    "text": 1500,
    "items": 12,
    "children": 6,
    "blocks": 8,
    "columns": 5,
    "rows": 10,
    "equation": 500,
    "field": 300,
    "presenters": 1000,
    "credit": 120,
}
BLOCK_TYPES = ("bullets", "numbered", "text", "box", "table", "equation")
BOX_STYLES = {"definition": "block", "example": "exampleblock", "alert": "alertblock"}
BOX_TITLES = {"definition": "Definition", "example": "Example", "alert": "Key point"}
TITLE_FIELDS = ("presenters", "course", "guide", "department", "institution", "date", "basedOn")
_IMAGE_NAME = re.compile(r"^img\d{1,3}$")

# --------------------------------------------------------------------------- normalising


def _text(value: object, limit: int = LIMITS["text"]) -> str:
    """Plain single-paragraph text: strings only, whitespace collapsed, length capped."""
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return ""
    return " ".join(str(value).split())[:limit]


def _multiline(value: object, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    lines = [" ".join(line.split()) for line in value.replace("\r", "").split("\n")]
    return "\n".join(line for line in lines if line)[:limit]


def _items(value: object) -> list[dict]:
    items = []
    for item in value if isinstance(value, list) else []:
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            continue
        text = _text(item.get("text"))
        children = [c for c in (_text(c) for c in item.get("children") or [] if isinstance(item.get("children"), list)) if c]
        if text or children:
            items.append({"text": text, "children": children[: LIMITS["children"]]})
    return items[: LIMITS["items"]]


def normalize_block(block: object) -> dict | None:
    """A clean block, or None when it is unusable."""
    if not isinstance(block, dict) or block.get("type") not in BLOCK_TYPES:
        return None
    kind = block["type"]
    if kind in ("bullets", "numbered"):
        items = _items(block.get("items"))
        return {"type": kind, "items": items} if items else None
    if kind == "text":
        text = _text(block.get("text"))
        return {"type": "text", "text": text} if text else None
    if kind == "box":
        style = block.get("style") if block.get("style") in BOX_STYLES else "definition"
        title = _text(block.get("title"), LIMITS["title"])
        text = _text(block.get("text"))
        return {"type": "box", "style": style, "title": title, "text": text} if text or title else None
    if kind == "table":
        header = [_text(c, LIMITS["field"]) for c in block.get("header") or [] if isinstance(block.get("header"), list)]
        rows = [r for r in block.get("rows") or [] if isinstance(r, list)] if isinstance(block.get("rows"), list) else []
        width = min(LIMITS["columns"], max([len(header)] + [len(r) for r in rows] + [0]))
        if not width:
            return None
        pad = lambda cells: (cells + [""] * width)[:width]  # noqa: E731
        header = pad(header)
        rows = [pad([_text(c, LIMITS["field"]) for c in r]) for r in rows][: LIMITS["rows"]]
        rows = [r for r in rows if any(r)]
        return {"type": "table", "header": header, "rows": rows} if any(header) or rows else None
    latex = _text(block.get("latex"), LIMITS["equation"])
    latex = re.sub(r"^(\$\$?|\\\[)\s*|\s*(\$\$?|\\\])$", "", latex).strip()
    return {"type": "equation", "latex": latex} if latex else None


def normalize_slide(slide: object) -> dict:
    if not isinstance(slide, dict):
        slide = {}
    blocks = [b for b in (normalize_block(b) for b in slide.get("blocks") or [] if isinstance(slide.get("blocks"), list)) if b]
    image = slide.get("image")
    if isinstance(image, dict) and isinstance(image.get("name"), str) and _IMAGE_NAME.match(image["name"]):
        image = {
            "name": image["name"],
            "query": _text(image.get("query"), LIMITS["field"]),
            "credit": _text(image.get("credit"), LIMITS["credit"]),
        }
    else:
        image = None
    return {
        "title": _text(slide.get("title"), LIMITS["title"]),
        "blocks": blocks[: LIMITS["blocks"]],
        "image": image,
        "source": _text(slide.get("source"), 80),
    }


def normalize_content(content: object) -> dict:
    """Validate deck content from the model or the browser into the exact shape above."""
    if not isinstance(content, dict) or not isinstance(content.get("slides"), list):
        raise AppError(HTTPStatus.BAD_REQUEST, "Send deck content with a list of slides.")
    slides = [normalize_slide(s) for s in content["slides"]]
    if not 1 <= len(slides) <= MAX_SLIDES - 1:
        raise AppError(HTTPStatus.BAD_REQUEST, f"A deck needs 1 to {MAX_SLIDES - 1} slides after the title slide.")
    raw_page = content.get("titlePage") if isinstance(content.get("titlePage"), dict) else {}
    title_page = {
        field: _multiline(raw_page.get(field), LIMITS["presenters"]) if field == "presenters" else _text(raw_page.get(field), LIMITS["field"])
        for field in TITLE_FIELDS
    }
    title = _text(content.get("title"), LIMITS["title"])
    if not title:
        raise AppError(HTTPStatus.BAD_REQUEST, "The deck needs a title.")
    return {
        "title": title,
        "subtitle": _text(content.get("subtitle"), LIMITS["title"]),
        "titlePage": title_page,
        "slides": slides,
    }


# --------------------------------------------------------------------------- inline text

_LATEX_SPECIALS = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}

# Characters pdflatex cannot print from UTF-8 input on its own: (text form, math form).
_GREEK = {
    "α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "ε": "epsilon", "ζ": "zeta", "η": "eta",
    "θ": "theta", "ι": "iota", "κ": "kappa", "λ": "lambda", "μ": "mu", "ν": "nu", "ξ": "xi", "π": "pi",
    "ρ": "rho", "σ": "sigma", "τ": "tau", "υ": "upsilon", "φ": "phi", "χ": "chi", "ψ": "psi", "ω": "omega",
    "Γ": "Gamma", "Δ": "Delta", "Θ": "Theta", "Λ": "Lambda", "Ξ": "Xi", "Π": "Pi", "Σ": "Sigma",
    "Φ": "Phi", "Ψ": "Psi", "Ω": "Omega", "∆": "Delta",
}
_MATH_SYMBOLS = {
    "→": "rightarrow", "←": "leftarrow", "↔": "leftrightarrow", "⇒": "Rightarrow", "⇐": "Leftarrow",
    "⇔": "Leftrightarrow", "↑": "uparrow", "↓": "downarrow", "≤": "leq", "≥": "geq", "≠": "neq",
    "≈": "approx", "≡": "equiv", "∞": "infty", "√": "surd", "∑": "sum", "∏": "prod", "∫": "int",
    "∂": "partial", "∇": "nabla", "∈": "in", "∉": "notin", "⊂": "subset", "⊆": "subseteq", "∪": "cup",
    "∩": "cap", "∀": "forall", "∃": "exists", "∅": "emptyset", "∝": "propto", "∧": "wedge", "∨": "vee",
    "⊕": "oplus", "⊗": "otimes", "∘": "circ", "≪": "ll", "≫": "gg", "∼": "sim", "≅": "cong", "⊥": "perp",
    "∥": "parallel", "∠": "angle", "✓": "checkmark", "−": "-",
}
_TEXT_ONLY = {
    "–": "--", "—": "---", "‘": "`", "’": "'", "“": "``", "”": "''", "„": ",,", "…": r"\ldots{}",
    "•": r"\textbullet{}", "′": "'", "″": "''", "€": r"\texteuro{}", "™": r"\texttrademark{}",
    "₹": "Rs. ", "\u00a0": " ", "\u200b": "",
}
_SUPERSCRIPTS = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ", "0123456789+-n"))
_SUBSCRIPTS = dict(zip("₀₁₂₃₄₅₆₇₈₉₊₋", "0123456789+-"))


def _unicode_text(ch: str) -> str | None:
    if ch in _TEXT_ONLY:
        return _TEXT_ONLY[ch]
    if ch in _GREEK:
        return f"$\\{_GREEK[ch]}$"
    if ch in _MATH_SYMBOLS:
        return f"$\\{_MATH_SYMBOLS[ch]}$" if _MATH_SYMBOLS[ch] != "-" else "-"
    if ch in _SUPERSCRIPTS and ch not in "¹²³":
        return f"\\textsuperscript{{{_SUPERSCRIPTS[ch]}}}"
    if ch in _SUBSCRIPTS:
        return f"$_{{{_SUBSCRIPTS[ch]}}}$"
    return None


def _unicode_math(ch: str) -> str | None:
    if ch in _GREEK:
        return f"\\{_GREEK[ch]} "
    if ch in _MATH_SYMBOLS:
        return f"\\{_MATH_SYMBOLS[ch]} " if _MATH_SYMBOLS[ch] != "-" else "-"
    if ch in _SUPERSCRIPTS:
        return f"^{{{_SUPERSCRIPTS[ch]}}}"
    if ch in _SUBSCRIPTS:
        return f"_{{{_SUBSCRIPTS[ch]}}}"
    if ch in ("–", "—"):
        return "-"
    return None


def _printable(ch: str) -> bool:
    """Characters pdflatex prints from UTF-8 with T1 fonts: ASCII, Latin-1 and Latin Extended-A."""
    return ch == "\n" or 0x20 <= ord(ch) < 0x7F or 0xA0 <= ord(ch) <= 0x17F


def latex_escape(text: str) -> str:
    """Escape plain text for LaTeX, mapping symbols pdflatex cannot print and dropping the rest."""
    out = []
    for ch in text:
        if ch in _LATEX_SPECIALS:
            out.append(_LATEX_SPECIALS[ch])
        elif (mapped := _unicode_text(ch)) is not None:
            out.append(mapped)
        elif _printable(ch):
            out.append(ch)
        else:
            log.info("Dropped character U+%04X that pdflatex cannot print", ord(ch))
    return "".join(out)


# Commands that could read or write files, or redefine TeX, are never passed through from math.
# Math is compiled only when every command in it is known to exist with the preamble's packages
# (amsmath, amssymb). Anything else (\SI, \unit, \degree, \input, ...) shows the formula as text,
# because one unknown command would stop the whole deck from compiling.
_MATH_COMMANDS = frozenset("""
alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi pi varpi rho varrho
sigma varsigma tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega
frac dfrac tfrac cfrac sqrt binom dbinom tbinom overline underline overbrace underbrace overrightarrow
overleftarrow widehat widetilde hat bar vec dot ddot tilde check breve acute grave mathring
left right big Big bigg Bigg bigl bigr Bigl Bigr middle
sum prod coprod int iint iiint oint bigcup bigcap bigoplus bigotimes lim limsup liminf max min sup inf arg
log ln lg exp sin cos tan cot sec csc sinh cosh tanh coth arcsin arccos arctan det dim ker gcd deg hom Pr mod bmod
pmod cdot cdots ldots dots vdots ddots times div pm mp ast star circ bullet oplus ominus otimes oslash odot
leq le geq ge neq ne approx equiv sim simeq cong propto ll gg prec succ preceq succeq doteq
leqslant geqslant lesssim gtrsim nless ngtr
in notin ni subset supset subseteq supseteq subsetneq supsetneq cup cap setminus emptyset varnothing
forall exists nexists neg lnot land lor wedge vee top bot vdash models
to gets rightarrow leftarrow Rightarrow Leftarrow leftrightarrow Leftrightarrow longrightarrow longleftarrow
Longrightarrow Longleftarrow longleftrightarrow mapsto longmapsto implies impliedby iff uparrow downarrow
Uparrow Downarrow updownarrow nearrow searrow nwarrow swarrow rightleftharpoons hookrightarrow
xrightarrow xleftarrow
infty partial nabla hbar ell Re Im aleph wp prime angle measuredangle triangle square blacksquare
perp parallel mid nmid therefore because
langle rangle lfloor rfloor lceil rceil lvert rvert lVert rVert vert Vert backslash
mathrm mathbf mathit mathsf mathtt mathcal mathbb mathfrak boldsymbol text textrm textbf textit operatorname
mathop mathbin mathrel
overset underset stackrel substack
quad qquad
begin end displaystyle textstyle scriptstyle
""".split())
_MATH_ENVIRONMENTS = frozenset(
    "matrix pmatrix bmatrix Bmatrix vmatrix Vmatrix smallmatrix cases aligned gathered".split()
)
_COMMAND = re.compile(r"\\([A-Za-z]+)|\\(.)", re.S)
_SPACING = set(",;:! {}|\\&%#_$")  # \, \; \{ \| \\ \& ... (symbol commands that always exist)
_TEXT_COMMANDS = frozenset({"text", "textrm", "textbf", "textit"})


def _math_text_ok(math: str) -> bool:
    """Text arguments inside math cannot contain live scripts or math-only commands.

    For example, \\text{kg\\,m^{2}} passes the command allow-list but fails with
    'Missing $ inserted'. The valid form is \\text{kg\\,m}^{2}. Invalid expressions
    are displayed as escaped text, like other math rejected by safe_math.
    """
    for match in _COMMAND.finditer(math):
        if match.group(1) not in _TEXT_COMMANDS:
            continue
        pos = match.end()
        while pos < len(math) and math[pos].isspace():
            pos += 1
        if pos == len(math) or math[pos] != "{":
            return False
        depth = 1
        pos += 1
        while pos < len(math) and depth:
            command = _COMMAND.match(math, pos)
            if command:
                name, symbol = command.groups()
                if name and name not in _TEXT_COMMANDS | {"quad", "qquad"}:
                    return False
                if symbol in {"|", "\\"}:
                    return False
                pos = command.end()
                continue
            if math[pos] in "^_":
                return False
            if math[pos] == "{":
                depth += 1
            elif math[pos] == "}":
                depth -= 1
            pos += 1
        if depth:
            return False
    return True


def _balanced(math: str) -> bool:
    depth = 0
    for match in re.finditer(r"(?<!\\)[{}]", math):
        depth += 1 if match.group(0) == "{" else -1
        if depth < 0:
            return False
    return depth == 0


def _math_ok(math: str) -> bool:
    """True when the math only uses known commands and well-formed structure."""
    for match in _COMMAND.finditer(math):
        name, symbol = match.groups()
        if name is not None and name not in _MATH_COMMANDS:
            return False
        if symbol is not None and symbol not in _SPACING:
            return False
    environments = re.findall(r"\\(begin|end)\{([^{}]*)\}", math)
    if len(environments) != len(re.findall(r"\\(?:begin|end)(?![A-Za-z])", math)):
        return False  # \begin without a {name}
    stack = []
    for kind, env in environments:
        if env not in _MATH_ENVIRONMENTS:
            return False
        if kind == "begin":
            stack.append(env)
        elif not stack or stack.pop() != env:
            return False
    if stack:
        return False
    bare = re.sub(r"\\.", "", math)  # drop escaped characters before checking specials
    if ("&" in bare or "\\\\" in math) and not environments:
        return False  # alignment and line breaks only work inside a matrix or cases
    if re.search(r"[%#]", bare):
        return False
    if re.search(r"[\^_]\s*(?:$|[}^_&])", math):
        return False  # x^ or x_ with nothing to raise or lower
    if re.search(r"([\^_])\s*(?:\{[^{}]*\}|\\[A-Za-z]+|[^\s{\\])\s*\1", math):
        return False  # double superscript or subscript, like x^2^3
    if len(re.findall(r"\\left(?![A-Za-z])", math)) != len(re.findall(r"\\right(?![A-Za-z])", math)):
        return False
    return _balanced(math)


def safe_math(math: str) -> str | None:
    """Math source that is safe to compile, or None if it must be shown as plain text."""
    converted = "".join(_unicode_math(ch) if _unicode_math(ch) is not None else ch for ch in math)
    converted = re.sub(r" {2,}", " ", "".join(ch for ch in converted if 0x20 <= ord(ch) < 0x7F))
    # ^^5c is TeX notation for a backslash, which would get past the command check.
    if not converted.strip() or "^^" in converted or not _math_ok(converted) or not _math_text_ok(converted):
        return None
    if re.search(r"(?<!\\)\$|\\\[|\\\]|\\\(|\\\)", converted):
        return None
    return converted.strip()


_MATH_TOKEN = re.compile(r"(\\\$|\$[^$]+\$)")


def _inline_plain(text: str) -> str:
    """Escape text, keeping $...$ math and treating \\$ as a literal dollar sign."""
    parts = []
    for token in _MATH_TOKEN.split(text):
        if not token:
            continue
        if token == "\\$":
            parts.append(r"\$")
        elif len(token) > 2 and token.startswith("$") and token.endswith("$"):
            math = safe_math(token[1:-1])
            parts.append(f"${math}$" if math else latex_escape(token))
        else:
            parts.append(latex_escape(token))
    return "".join(parts)


def inline(text: str) -> str:
    """Render content text: **bold**, $math$ and plain text, safely escaped."""
    pieces = text.split("**")
    if len(pieces) % 2 == 0:  # an unmatched ** is shown as typed
        pieces = pieces[:-2] + [pieces[-2] + "**" + pieces[-1]]
    out = []
    for index, piece in enumerate(pieces):
        rendered = _inline_plain(piece)
        out.append(f"\\textbf{{{rendered}}}" if index % 2 and rendered.strip() else rendered)
    return "".join(out)


# --------------------------------------------------------------------------- frame fitting

_FRAME_HEAD_RE = re.compile(r"\\begin\s*\{frame\}\s*(?:\[[^\]]*\])?\s*(?:\{(?:[^{}]|\{[^{}]*\})*\})?")
_SIZE_RE = re.compile(r"\\(?:small|footnotesize|scriptsize|tiny)\b")
_COLUMN_START_RE = re.compile(r"\\column\s*\{[^}]*\}|\\begin\{column\}(?:\[[^\]]*\])?\{[^}]*\}")


def _visible_words(frame: str) -> int:
    """Rough count of words a frame displays, ignoring comments and LaTeX commands."""
    text = re.sub(r"(?<!\\)%[^\n]*", " ", frame)
    text = re.sub(r"\\(?:begin|end)\s*\{[^}]*\}(?:\{[^}]*\})?", " ", text)
    text = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", text)
    return len(re.findall(r"[A-Za-z0-9][\w'\-]*", text))


def _with_shrink(frame: str) -> str:
    """Add Beamer's shrink option: it measures the frame and scales it down only if it overflows."""
    match = re.match(r"\\begin\s*\{frame\}\s*(\[([^\]]*)\])?", frame)
    options = [o.strip() for o in (match.group(2) or "").split(",") if o.strip()]
    if any(o.startswith(("shrink", "allowframebreaks")) for o in options):
        return frame
    options.append("shrink=1")
    return f"\\begin{{frame}}[{','.join(options)}]" + frame[match.end():]


def _resize_frame(frame: str) -> str:
    head = _FRAME_HEAD_RE.match(frame)
    if not head:
        return frame
    body = frame[head.end():]
    words = _visible_words(body)
    has_columns = "\\begin{columns}" in body
    has_table = "\\begin{tabular" in body
    blocks = len(re.findall(r"\\begin\{(?:block|exampleblock|alertblock)\}", body))
    load = words * (1.6 if has_columns else 1.0) + 25 * blocks + (20 if has_table else 0)
    if load <= 115:
        return frame
    size = "\\footnotesize" if load > 150 else "\\small"
    if has_columns:
        # Beamer resets the font size inside each column, so the size must go inside them.
        body = _SIZE_RE.sub("", body)
        body = _COLUMN_START_RE.sub(lambda m: f"{m.group(0)}\n  {size}", body)
        return frame[: head.end()] + body
    existing = _SIZE_RE.search(body[:200])
    if existing:
        if existing.group(0) != "\\small" or size == "\\small":
            return frame  # an equal or smaller size is already set
        body = body[: existing.start()] + body[existing.end():]
    return f"{frame[:head.end()]}\n  {size}{body}"


def fit_frame(frame: str) -> str:
    """Make a frame's content fit on the slide.

    Dense frames get a smaller font first (two-column image frames have about 60% of the width,
    so they shrink sooner); Beamer's shrink option then guarantees nothing runs off the slide.
    """
    return _with_shrink(_resize_frame(frame))


def add_source_footer(frame: str, label: str) -> str:
    """Append a small 'Source: pp. 3-5' line at the bottom of a frame."""
    if not label:
        return frame
    note = f"\n  \\par\\vfill{{\\tiny\\color{{gray}} Source: {latex_escape(label)}}}\n"
    end = frame.rfind("\\end{frame}")
    return frame[:end].rstrip() + note + frame[end:]


# --------------------------------------------------------------------------- rendering


def _render_items(items: list[dict], env: str) -> str:
    lines = [f"\\begin{{{env}}}"]
    for item in items:
        lines.append(f"  \\item {inline(item['text'])}")
        if item["children"]:
            lines.append("  \\begin{itemize}")
            lines += [f"    \\item {inline(child)}" for child in item["children"]]
            lines.append("  \\end{itemize}")
    lines.append(f"\\end{{{env}}}")
    return "\n".join(lines)


def render_block(block: dict) -> str:
    kind = block["type"]
    if kind == "bullets":
        return _render_items(block["items"], "itemize")
    if kind == "numbered":
        return _render_items(block["items"], "enumerate")
    if kind == "text":
        return inline(block["text"]) + "\\par"
    if kind == "box":
        env = BOX_STYLES[block["style"]]
        title = inline(block["title"] or BOX_TITLES[block["style"]])
        return f"\\begin{{{env}}}{{{title}}}\n{inline(block['text'])}\n\\end{{{env}}}"
    if kind == "table":
        width = len(block["header"])
        spec = "".join(f"p{{{0.9 / width:.3f}\\textwidth}}" for _ in range(width))
        lines = [f"\\begin{{tabular}}{{{spec}}}", "\\toprule"]
        if any(block["header"]):
            lines += [" & ".join(f"\\textbf{{{inline(c)}}}" if c else "" for c in block["header"]) + " \\\\", "\\midrule"]
        lines += [" & ".join(inline(c) for c in row) + " \\\\" for row in block["rows"]]
        lines.append("\\bottomrule")
        lines.append("\\end{tabular}")
        return "\n".join(lines)
    math = safe_math(block["latex"])
    return f"\\[ {math} \\]" if math else inline(block["latex"]) + "\\par"


def _image_query(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s\-']", " ", text).split())[:120]


def render_slide(slide: dict) -> str:
    body = "\n".join(render_block(block) for block in slide["blocks"]) or "\\mbox{}"
    if slide["image"]:
        body = "\n".join([
            "\\begin{columns}[T]",
            "\\column{0.6\\textwidth}",
            body,
            "\\column{0.36\\textwidth}",
            "\\centering",
            f"% image: {_image_query(slide['image']['query'] or slide['title'])}",
            f"\\includegraphics[width=\\textwidth,height=0.7\\textheight,keepaspectratio]{{{slide['image']['name']}}}",
            *([f"\\par\\vspace{{2pt}}{{\\fontsize{{5}}{{6}}\\selectfont\\color{{gray}} {latex_escape(slide['image']['credit'])}\\par}}"]
              if slide["image"].get("credit") else []),
            "\\end{columns}",
        ])
    frame = f"\\begin{{frame}}[t]{{{inline(slide['title'])}}}\n{body}\n\\end{{frame}}"
    return add_source_footer(fit_frame(frame), slide["source"])


def short_title(title: str) -> str:
    """Footer title: the part before a colon, limited to a few words so it fits the footline."""
    short = re.split(r"\s*[:–—|]\s*|\s+-\s+", title, maxsplit=1)[0].strip() or title
    words = short.split()
    return " ".join(words[:5]) if len(words) > 5 else short


LINE_BREAK = " \\\\ "


def _title_block(content: dict) -> list[str]:
    page = content["titlePage"]
    title = inline(content["title"])
    lines = [rf"\title[{latex_escape(short_title(content['title']))}]{{{title}}}"]
    if content["subtitle"]:
        lines.append(rf"\subtitle{{{inline(content['subtitle'])}}}")
    # A name made only of characters pdflatex cannot print renders as nothing; an empty line between
    # \\ breaks stops compilation ("There's no line here to end"), so such names are left out.
    presenters = [p for p in page["presenters"].split("\n") if p and inline(p).strip()]
    if presenters:
        short = presenters[0][:40] + (" et al." if len(presenters) > 1 else "")
        names = LINE_BREAK.join(inline(p) for p in presenters)
        lines.append(rf"\author[{latex_escape(short)}]{{{names}}}")
    else:
        lines.append(r"\author{}")
    institute = []
    if page["course"]:
        institute.append(inline(page["course"]))
    if page["guide"]:
        institute.append("Guide: " + inline(page["guide"]))
    place = ", ".join(inline(v) for v in (page["department"], page["institution"]) if v)
    if place:
        institute.append(place)
    if page["basedOn"]:
        institute.append("Based on: " + inline(page["basedOn"]))
    institute = [line for line in institute if line.strip() and line.strip() != "Guide:"]
    if institute:
        lines.append(rf"\institute[]{{{LINE_BREAK.join(institute)}}}")
    lines.append(rf"\date{{{inline(page['date'])}}}")
    return lines


def render_deck(content: dict) -> str:
    """Render normalized content as a complete Beamer document (title slide plus one frame per slide)."""
    preamble = [
        r"\documentclass[aspectratio=169,11pt]{beamer}",
        r"\usetheme{Madrid}",
        r"\usepackage[utf8]{inputenc}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage{lmodern}",
        r"\usepackage{amsmath,amssymb}",
        r"\usepackage{booktabs}",
        r"\usepackage{graphicx}",
        r"\setbeamertemplate{navigation symbols}{}",
        r"\setbeamertemplate{itemize items}[circle]",
        r"\setbeamerfont{frametitle}{size=\large}",
        *_title_block(content),
        "",
    ]
    body = [r"\begin{document}", "", "\\begin{frame}\n  \\titlepage\n\\end{frame}", ""]
    for slide in content["slides"]:
        body += [render_slide(slide), ""]
    body.append(r"\end{document}")
    return "\n".join(preamble + body) + "\n"
