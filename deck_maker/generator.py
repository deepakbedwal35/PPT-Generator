"""Gemini AI Beamer LaTeX generation.

Generation runs in two stages so that decks are content-rich and can be any length:

1. Planning (prompt engineering): the raw topic is analysed and expanded into a refined
   brief (audience, objective, depth) and a structured JSON outline with substantive key
   points for every slide.
2. Writing: the outline is turned into Beamer frames in small batches (run in parallel),
   so each call has room for detailed content and long decks never hit output limits.
   The frames are stitched under a fixed, known-good preamble.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from http import HTTPStatus
import json
import os
import re
import time
from typing import Callable
import urllib.error
import urllib.request
from urllib.parse import quote

from deck_maker import rag
from deck_maker.compiler import beamer_source
from deck_maker.config import DEFAULT_MODEL, MAX_SLIDES, MIN_SLIDES
from deck_maker.exceptions import AppError

BATCH_SIZE = 5
MAX_PARALLEL_CALLS = 4

_FRAME_RE = re.compile(r"\\begin\s*\{frame\}.*?\\end\s*\{frame\}", re.S)


def count_frames(latex: str) -> int:
    """Count explicit \\begin{frame} occurrences in uncommented LaTeX."""
    uncommented = re.sub(r"(?<!\\)%[^\n]*", "", latex)
    return len(re.findall(r"\\begin\s*\{frame\}", uncommented))


def validate_request(brief: object, slide_count: object) -> str:
    """Check the brief and slide count, returning the stripped brief."""
    if not isinstance(brief, str) or not brief.strip() or len(brief) > 4000:
        raise AppError(HTTPStatus.BAD_REQUEST, "Enter a presentation brief of 1 to 4,000 characters.")
    if type(slide_count) is not int or not MIN_SLIDES <= slide_count <= MAX_SLIDES:
        raise AppError(HTTPStatus.BAD_REQUEST, f"Choose between {MIN_SLIDES} and {MAX_SLIDES} slides.")
    return brief.strip()


# --------------------------------------------------------------------------- Gemini call


def call_gemini(
    system: str,
    user: str,
    *,
    json_output: bool = False,
    max_tokens: int = 16000,
    temperature: float = 0.7,
    urlopen_fn: Callable | None = None,
    sleep_fn: Callable | None = None,
) -> str:
    """Make one Gemini generateContent call and return the non-thought text."""
    urlopen = urlopen_fn or urllib.request.urlopen
    sleep = sleep_fn or time.sleep

    api_key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL") or DEFAULT_MODEL
    if not api_key:
        raise AppError(HTTPStatus.SERVICE_UNAVAILABLE, "Set GEMINI_API_KEY in .env to generate LaTeX.")

    config: dict = {"maxOutputTokens": max_tokens, "temperature": temperature}
    if json_output:
        config["responseMimeType"] = "application/json"
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": config,
    }
    request = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )

    try:
        max_attempts = 4
        for attempt in range(max_attempts):
            try:
                with urlopen(request, timeout=120) as response:
                    result = json.load(response)
                break
            except urllib.error.HTTPError as error:
                if error.code not in (429, 500, 502, 503, 504) or attempt == max_attempts - 1:
                    raise
                error.close()
                sleep(2 ** (attempt + 1))
    except urllib.error.HTTPError as error:
        hint = {
            400: "Check the request and configured model.",
            403: "Check the API key and its permissions.",
            404: "The configured model is unavailable for this API key.",
            429: "Gemini quota or rate limit reached. Check billing or try later.",
            503: "Gemini service is temporarily overloaded. Try again shortly, or use 'Load example' / paste your Beamer code directly.",
        }.get(error.code, "Try again later.")
        error.close()
        raise AppError(HTTPStatus.BAD_GATEWAY, f"Gemini returned HTTP {error.code}. {hint}") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise AppError(HTTPStatus.BAD_GATEWAY, "Could not reach Gemini. Try again.") from error

    candidates = result.get("candidates") or [{}]
    if candidates[0].get("finishReason") not in (None, "STOP"):
        raise AppError(
            502,
            f"Gemini could not finish the response ({candidates[0].get('finishReason')}). Try again or use fewer slides.",
        )
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(
        part.get("text", "") for part in parts if isinstance(part.get("text"), str) and not part.get("thought")
    )
    if not text.strip():
        raise AppError(HTTPStatus.BAD_GATEWAY, "Gemini returned an empty response. Try again.")
    return text


# --------------------------------------------------------------------------- Stage 1: plan

PLANNER_INSTRUCTIONS = """\
You are a senior presentation strategist and subject-matter expert. A user typed a short or rough \
presentation request. Your job is to engineer it into a complete, expert-level plan for a slide deck.

STEP 1 - Analyse the request (think silently, do not output this reasoning):
- Identify the core subject, the domain, and any sub-topics the user named or clearly implied.
- Infer the most likely audience (students, executives, engineers, general public...) and their level, \
unless the user stated it. Infer the purpose (teach, persuade, inform, report, pitch).
- Decide what a real expert would cover on this topic for that audience: definitions, how it works, \
key components, history or context where useful, worked examples, real-world applications, \
comparisons, trade-offs, common pitfalls, current state of the art, and practical takeaways.
- Order the material into a logical narrative: context -> foundations -> depth -> application -> synthesis.

STEP 2 - Produce the plan as JSON with exactly this shape:
{
  "title": "Specific, informative deck title (not just the raw topic)",
  "subtitle": "One-line framing of the angle or scope",
  "audience": "Who the deck is for and their assumed background",
  "objective": "What the audience should understand or be able to do afterwards",
  "refined_brief": "3-5 sentence expanded brief describing scope, depth and tone",
  "slides": [
    {
      "title": "Specific slide title (max ~8 words)",
      "layout": "one of: agenda, concept, process, comparison, example, data, timeline, case_study, summary",
      "key_points": ["4 to 6 substantive points"],
      "detail": "Optional: a formula, worked example, short definition, or comparison data the slide should show",
      "image": "2-4 word encyclopedia-style image search phrase naming the slide's concrete subject, or empty string"
    }
  ]
}

RULES FOR THE SLIDES ARRAY:
- It must contain EXACTLY the number of slides requested in the message. The title slide is generated \
separately and is NOT part of this array.
- If there are 6 or more slides, the first one is an agenda/overview slide. The last slide is always a \
"Key Takeaways" summary slide with concrete, specific takeaways (never a 'Thank you' or 'Questions' slide).
- Every slide covers a distinct sub-topic; no repetition or filler between slides. With many slides, go \
deeper (separate slides for components, mechanisms, examples, case studies, comparisons, pitfalls, \
best practices, future directions) rather than repeating ideas.
- key_points must be SUBSTANTIVE and SPECIFIC: each is a concrete fact, mechanism, cause-effect, \
example, step, or trade-off written as a full informative phrase of 8-20 words. Never write vague points \
like "It is important", "Many benefits", "Has applications".
- Use well-established facts, named examples, standard formulas and widely known figures where they \
genuinely help. Do not invent statistics, quotes, or citations; if unsure of a number, describe the \
relationship qualitatively instead.
- "image" is non-empty only when a diagram or real photo of the slide's literal subject would help \
(e.g. "neural network diagram", "wind turbine farm"). Never metaphors, people, emotions or abstract words. \
Agenda and summary slides always use "".
- Plain text only in JSON (no LaTeX, no Markdown).
"""


GROUNDED_PLANNER_INSTRUCTIONS = """
SOURCE DOCUMENT MODE (overrides the rules above where they conflict):
- The message includes passages from the user's own document, each labelled [chunk: <id>] (page N).
- Build the plan ONLY from these passages. Every key point, detail, example, formula and number must
  come from them. Do not add outside facts, even well-known ones. Follow the document's own structure,
  terminology and notation.
- Add to every slide a "sources" array listing the 1-4 chunk ids the slide is based on, copied exactly
  from the labels (e.g. "p12_c3"). Agenda slides use []. Never invent chunk ids.
- Add a top-level boolean "covered": false if the passages do not actually address the requested
  topic (then the slides may be empty), otherwise true.
- If the passages are thin for the requested slide count, go deeper on what they do contain
  (definitions, steps, examples, comparisons found in the text) instead of inventing material.
- "image" phrases may still name the literal subject of a slide.
"""


FIGURE_PLANNER_INSTRUCTIONS = """
FIGURES FROM THE DOCUMENT:
- The message also lists figures from the user's document, labelled [figure: <id>] with page and caption.
- When one of them directly illustrates a slide (same page range or matching caption), set that slide's
  "figure" to its id (e.g. "fig3") and "image" to "". Use each figure at most once, never on agenda or
  summary slides, and never invent ids. Other slides use "figure": "".
- Prefer the document's own figures over "image" search phrases.
"""


def _clean_json(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text


def _parse_plan(text: str) -> dict:
    try:
        plan = json.loads(_clean_json(text))
    except json.JSONDecodeError as error:
        raise AppError(HTTPStatus.BAD_GATEWAY, "Gemini returned an invalid deck plan. Try again.") from error
    if not isinstance(plan, dict) or not isinstance(plan.get("slides"), list):
        raise AppError(HTTPStatus.BAD_GATEWAY, "Gemini returned an invalid deck plan. Try again.")
    slides = []
    for slide in plan["slides"]:
        if not isinstance(slide, dict) or not str(slide.get("title", "")).strip():
            continue
        points = slide.get("key_points")
        slides.append(
            {
                "title": str(slide["title"]).strip(),
                "layout": str(slide.get("layout", "concept")).strip() or "concept",
                "key_points": [str(p).strip() for p in points if str(p).strip()] if isinstance(points, list) else [],
                "detail": str(slide.get("detail", "") or "").strip(),
                "image": str(slide.get("image", "") or "").strip(),
                "sources": [str(s).strip() for s in slide.get("sources") or [] if str(s).strip()]
                if isinstance(slide.get("sources"), list)
                else [],
                "figure": str(slide.get("figure", "") or "").strip(),
            }
        )
    plan["slides"] = slides
    plan["covered"] = plan.get("covered") is not False
    for key in ("title", "subtitle", "audience", "objective", "refined_brief"):
        plan[key] = str(plan.get(key, "") or "").strip()
    return plan


def plan_deck(
    brief: str,
    content_slides: int,
    call: Callable[..., str],
    context: list[rag.Chunk] | None = None,
    figures: list[rag.Figure] | None = None,
) -> dict:
    """Stage 1: turn the raw topic into a refined brief and a slide-by-slide outline.

    With `context` (passages retrieved from the user's PDF) the plan is built only from those
    passages and every slide lists the chunk ids it draws on. With `figures` (images from that
    PDF) the planner may assign a figure to a slide."""
    system = PLANNER_INSTRUCTIONS + (GROUNDED_PLANNER_INSTRUCTIONS if context is not None else "")
    if figures:
        system += FIGURE_PLANNER_INSTRUCTIONS
    user = (
        f"Number of content slides required in the slides array: {content_slides}\n\n"
        f"User's presentation request:\n{brief}"
    )
    if context is not None:
        user += f"\n\nPASSAGES FROM THE USER'S DOCUMENT:\n\n{rag.format_context(context)}"
    if figures:
        user += f"\n\nFIGURES IN THE USER'S DOCUMENT:\n{rag.format_figures(figures)}"
    tokens = min(60000, 2000 + content_slides * 450)
    plan = _parse_plan(call(system, user, json_output=True, max_tokens=tokens))
    if context is not None and not plan["covered"]:
        raise AppError(
            HTTPStatus.UNPROCESSABLE_ENTITY,
            "The uploaded PDF does not seem to cover this topic. Check the topic or upload a different document.",
        )
    if len(plan["slides"]) < content_slides:
        retry_user = user + (
            f"\n\nYour previous plan had {len(plan['slides'])} slides. It MUST have exactly {content_slides}. "
            "Add more distinct, deeper sub-topics to reach the count."
        )
        plan = _parse_plan(call(system, retry_user, json_output=True, max_tokens=tokens))
        if len(plan["slides"]) < content_slides:
            raise AppError(
                HTTPStatus.BAD_GATEWAY,
                f"Gemini planned {len(plan['slides'])} slides instead of {content_slides}. Try generating again.",
            )
    if len(plan["slides"]) > content_slides:
        # Keep the closing summary slide; drop surplus slides before it.
        plan["slides"] = plan["slides"][: content_slides - 1] + plan["slides"][-1:]
    if not plan["title"]:
        plan["title"] = brief.splitlines()[0][:80]
    if context is not None:
        allowed = [chunk.chunk_id for chunk in context]
        for slide in plan["slides"]:
            slide["sources"] = rag.verify_citations(slide["sources"], allowed)
    else:
        for slide in plan["slides"]:
            slide["sources"] = []
    _attach_figures(plan, figures or [])
    return plan


def _attach_figures(plan: dict, figures: list[rag.Figure]) -> None:
    """Keep only real, unused figure ids; a slide with a figure gets the image layout."""
    by_id = {f.figure_id: f for f in figures}
    used: set[str] = set()
    for slide in plan["slides"]:
        figure = by_id.get(slide["figure"])
        if figure is None or figure.figure_id in used or slide["layout"] in ("agenda", "summary"):
            slide["figure"] = ""
            continue
        used.add(figure.figure_id)
        slide["image"] = figure.caption[:80] or f"figure from page {figure.page}"


# --------------------------------------------------------------------------- Stage 2: write

WRITER_INSTRUCTIONS = r"""You are an expert LaTeX Beamer author and subject-matter teacher. You write the
body frames of a professional 16:9 Beamer deck from a slide plan. The preamble, title slide and
\begin{document} already exist: output ONLY the requested frame environments, in order, and nothing else
(no preamble, no \documentclass, no \begin{document}, no Markdown fences, no commentary).

FRAME FORMAT
- Each slide is exactly one \begin{frame}[t]{Slide Title} ... \end{frame}.
- Never use \titlepage, allowframebreaks, overlays (\pause, \only, <1->), \section, loops or custom macros.

CONTENT - RICH, SPECIFIC, EXPERT
- Expand every planned key point into clear, informative content. Explain mechanisms, causes, steps and
  consequences, not just labels. Each bullet is a complete, specific statement (about 10-22 words).
- Use \textbf{...} for the key term in each bullet. Use nested itemize (max 2 sub-bullets) for a short
  example, number, or clarification where it adds value.
- Pick the layout that best suits the slide:
  * concept: 4-6 bullets, optionally a \begin{block}{Definition} ... \end{block}.
  * process / timeline: \begin{enumerate} with 4-6 ordered steps, each with what happens and why.
  * comparison: a booktabs table (\toprule, \midrule, \bottomrule) with 3-5 rows, or two \column blocks.
  * example / case_study: a \begin{exampleblock}{...} with a concrete worked example or real case.
  * data: a table or equation (\[ ... \]) with a one-line interpretation.
  * agenda: an enumerate of the deck's main sections (use the outline provided).
  * summary: 5-6 concrete takeaways, plus optionally an \begin{alertblock}{...} with the single key message.
- Use well-established facts, standard formulas and named real-world examples. Do not invent statistics,
  quotes or citations.

FIT ON THE SLIDE (very important)
- A 16:9 slide holds about 90-120 words of body text. Stay within that budget.
- If a frame has more than 5 bullets, a table plus bullets, or a block plus bullets, start its body with
  \small. If it is very dense, use \footnotesize instead. Never let content overflow.
- Tables: at most 5 rows and 4 columns; use p{...} column widths summing to at most 0.9\textwidth for text.

LATEX CORRECTNESS
- Must compile with pdflatex using only: amsmath, amssymb, booktabs, graphicx (already loaded).
- Escape special characters in text: \& \% \$ \# \_ \{ \} and use \textasciitilde{} / \textasciicircum{}.
- Use $...$ for inline math and \[...\] for display math. Balance every environment and brace.
"""

IMAGE_INSTRUCTIONS = r"""
IMAGES
- A slide whose plan includes an "image" phrase gets a two-column layout, using exactly this pattern
  (N is the frame number given for that slide):
  \begin{columns}[T]
  \column{0.6\textwidth}
  ...the slide's content...
  \column{0.36\textwidth}
  \centering
  % image: <the image phrase from the plan>
  \includegraphics[width=\textwidth,height=0.7\textheight,keepaspectratio]{imgN}
  \end{columns}
- With an image the text column is narrow: use 3-4 bullets and at most one sub-bullet so it fits.
- Slides without an "image" phrase must NOT use \includegraphics.
"""

GROUNDED_WRITER_INSTRUCTIONS = r"""
SOURCE DOCUMENT MODE
- Each FRAME comes with SOURCE EXCERPTS from the user's document. Base every fact, number, definition,
  formula and example on those excerpts. You may rephrase, simplify and explain, but do not add facts,
  figures or examples that are not in the excerpts.
- Keep the document's terminology and notation. Do not mention chunk ids or page numbers: source
  references are added to each slide automatically.
"""

NO_IMAGE_INSTRUCTIONS = "\nDo not use \\includegraphics, external files, external fonts or network resources.\n"


def _slide_spec(number: int, slide: dict, include_images: bool, excerpts: list[rag.Chunk] | None = None) -> str:
    lines = [f"FRAME {number}: {slide['title']}", f"  layout: {slide['layout']}"]
    lines += [f"  - {point}" for point in slide["key_points"]]
    if slide["detail"]:
        lines.append(f"  detail to include: {slide['detail']}")
    if include_images and slide["image"]:
        lines.append(f"  image: {slide['image']}  (use img{number})")
    if excerpts:
        lines.append("  SOURCE EXCERPTS for this frame:")
        lines += [f'    (page {c.page}) "{c.text}"' for c in excerpts]
    return "\n".join(lines)


def _deck_context(plan: dict) -> str:
    outline = "\n".join(f"{i}. {s['title']}" for i, s in enumerate(plan["slides"], 2))
    return (
        f"DECK TITLE: {plan['title']}\n"
        f"SUBTITLE: {plan['subtitle']}\n"
        f"AUDIENCE: {plan['audience']}\n"
        f"OBJECTIVE: {plan['objective']}\n"
        f"BRIEF: {plan['refined_brief']}\n\n"
        f"FULL OUTLINE (frame 1 is the title slide, already written):\n{outline}"
    )


def extract_frames(text: str) -> list[str]:
    """Return every complete frame environment in model output."""
    text = re.sub(r"^```(?:latex|tex)?\s*|\s*```$", "", text.strip())
    return [fit_frame(match.group(0).strip()) for match in _FRAME_RE.finditer(text)]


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


def fit_frame(frame: str) -> str:
    """Make a frame's content fit on the slide.

    Dense frames get a smaller font first (two-column image frames have about 60% of the width,
    so they shrink sooner); Beamer's shrink option then guarantees nothing runs off the slide.
    """
    return _with_shrink(_resize_frame(frame))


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
            return frame  # the model already chose an equal or smaller size
        body = body[: existing.start()] + body[existing.end():]
    return f"{frame[:head.end()]}\n  {size}{body}"


def write_batch(
    plan: dict,
    batch: list[tuple[int, dict]],
    include_images: bool,
    call: Callable[..., str],
    excerpts: dict[int, list[rag.Chunk]] | None = None,
) -> list[str]:
    """Stage 2: write the frames for one batch of planned slides.

    `excerpts` maps frame numbers to the document passages that frame must be written from."""
    system = WRITER_INSTRUCTIONS + (IMAGE_INSTRUCTIONS if include_images else NO_IMAGE_INSTRUCTIONS)
    if excerpts is not None:
        system += GROUNDED_WRITER_INSTRUCTIONS
    specs = "\n\n".join(
        _slide_spec(n, slide, include_images, (excerpts or {}).get(n)) for n, slide in batch
    )
    user = (
        f"{_deck_context(plan)}\n\n"
        f"Write exactly {len(batch)} frames, one for each slide below, in this order:\n\n{specs}"
    )
    tokens = min(32000, 1500 + len(batch) * 1400)
    frames: list[str] = []
    for attempt in range(2):
        prompt = user if not attempt else user + (
            f"\n\nYour previous answer contained {len(frames)} complete frames. "
            f"Return exactly {len(batch)} complete \\begin{{frame}}...\\end{{frame}} environments."
        )
        frames = extract_frames(call(system, prompt, max_tokens=tokens))
        if len(frames) >= len(batch):
            return frames[: len(batch)]
    raise AppError(
        HTTPStatus.BAD_GATEWAY,
        f"Gemini wrote {len(frames)} frames instead of {len(batch)} for slides "
        f"{batch[0][0]}-{batch[-1][0]}. Try generating again.",
    )


# --------------------------------------------------------------------------- Assembly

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


def latex_escape(text: str) -> str:
    """Escape plain text for use inside LaTeX."""
    return "".join(_LATEX_SPECIALS.get(ch, ch) for ch in text)


def _short_title(title: str) -> str:
    """Footer title: the part before a colon, limited to a few words so it fits the footline."""
    short = re.split(r"\s*[:–—|]\s*|\s+-\s+", title, maxsplit=1)[0].strip() or title
    words = short.split()
    return " ".join(words[:5]) if len(words) > 5 else short


def assemble_document(plan: dict, frames: list[str], source_name: str = "") -> str:
    """Stitch the generated frames under a fixed preamble and title slide."""
    title = latex_escape(plan["title"])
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
        rf"\title[{latex_escape(_short_title(plan['title']))}]{{{title}}}",
    ]
    if plan.get("subtitle"):
        preamble.append(rf"\subtitle{{{latex_escape(plan['subtitle'])}}}")
    preamble.append(r"\author{}")
    if source_name:
        preamble.append(rf"\institute[]{{Based on: {latex_escape(source_name)}}}")
    preamble += [r"\date{\today}", ""]
    body = [r"\begin{document}", "", "\\begin{frame}\n  \\titlepage\n\\end{frame}", ""]
    for frame in frames:
        body += [frame, ""]
    body.append(r"\end{document}")
    return "\n".join(preamble + body) + "\n"


# --------------------------------------------------------------------------- Grounding

PLAN_CONTEXT_LIMIT = 60  # passages the planner sees (about 70k characters at most)
SLIDE_EXCERPTS = 5  # passages each slide is written from


def planning_context(index: rag.DocumentIndex, brief: str, content_slides: int) -> list[rag.Chunk]:
    """Passages for the planner: the whole document when it is short, else the best matches for
    the topic (each line of a multi-line brief is searched too, for coverage)."""
    limit = min(PLAN_CONTEXT_LIMIT, 15 + 3 * content_slides)
    if len(index.chunks) <= limit:
        return list(index.chunks)
    queries = [brief] + [line.strip() for line in brief.splitlines() if len(line.strip()) > 3][1:6]
    return index.gather(queries, limit, per_query=limit)


def slide_excerpts(index: rag.DocumentIndex, slides: list[tuple[int, dict]]) -> dict[int, list[rag.Chunk]]:
    """For each slide, the passages the planner cited plus the best fresh matches for its content."""
    queries = [f"{slide['title']}. " + " ".join(slide["key_points"]) for _, slide in slides]
    hits = index.search_many(queries, SLIDE_EXCERPTS)
    result = {}
    for (number, slide), found in zip(slides, hits):
        chosen = {cid: index.by_id[cid] for cid in slide["sources"] if cid in index.by_id}
        for chunk in found:
            if len(chosen) >= SLIDE_EXCERPTS:
                break
            chosen.setdefault(chunk.chunk_id, chunk)
        result[number] = list(chosen.values())
    return result


def add_source_footer(frame: str, label: str) -> str:
    """Append a small 'Source: pp. 3-5' line at the bottom of a frame."""
    if not label:
        return frame
    note = f"\n  \\par\\vfill{{\\tiny\\color{{gray}} Source: {latex_escape(label).replace('–', '--')}}}\n"
    end = frame.rfind("\\end{frame}")
    return frame[:end].rstrip() + note + frame[end:]


def _source_label(
    index: rag.DocumentIndex, slide: dict, excerpts: list[rag.Chunk], figure: rag.Figure | None = None
) -> str:
    if slide["layout"] in ("agenda", "summary"):
        return ""
    cited = [index.by_id[cid] for cid in slide["sources"] if cid in index.by_id]
    pages = [chunk.page for chunk in (cited or excerpts[:2])] + ([figure.page] if figure else [])
    return rag.page_label(pages)


@dataclass
class Deck:
    latex: str
    images: dict[str, bytes] = field(default_factory=dict)  # e.g. {"img4.png": <figure from the PDF>}


def generate_latex(*args, **kwargs) -> str:
    """Generate a complete Beamer document (see generate_deck); returns only the LaTeX."""
    return generate_deck(*args, **kwargs).latex


def generate_deck(
    brief: object,
    slide_count: object,
    include_images: bool = False,
    urlopen_fn: Callable | None = None,
    sleep_fn: Callable | None = None,
    source_pdf: bytes | None = None,
    source_name: str = "",
    index: rag.DocumentIndex | None = None,
) -> Deck:
    """Generate a complete, content-rich Beamer document with exactly `slide_count` frames.

    With `source_pdf` (or a prebuilt `index`) the deck is grounded in that document: the topic
    is retrieved from it, slides are written only from retrieved passages, and each slide shows
    the pages it came from. With images on, the document's own figures are placed on matching
    slides and returned in `Deck.images`; other image slides are left for web search."""
    brief = validate_request(brief, slide_count)

    def call(system: str, user: str, **kwargs) -> str:
        return call_gemini(system, user, urlopen_fn=urlopen_fn, sleep_fn=sleep_fn, **kwargs)

    if index is None and source_pdf:
        index = rag.build_index(source_pdf)

    context = planning_context(index, brief, slide_count - 1) if index else None
    if context is not None and not context:
        raise AppError(
            HTTPStatus.UNPROCESSABLE_ENTITY,
            "Nothing in the uploaded PDF matches this topic. Check the topic or upload a different document.",
        )
    figures = index.figures() if index and include_images else []
    plan = plan_deck(brief, slide_count - 1, call, context, figures)
    numbered = list(enumerate(plan["slides"], 2))
    figure_by_id = {f.figure_id: f for f in figures}
    slide_figures = {n: figure_by_id[s["figure"]] for n, s in numbered if s["figure"] in figure_by_id}
    excerpts = slide_excerpts(index, numbered) if index else None
    batches = [numbered[i : i + BATCH_SIZE] for i in range(0, len(numbered), BATCH_SIZE)]
    with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL_CALLS, len(batches))) as pool:
        results = list(pool.map(lambda batch: write_batch(plan, batch, include_images, call, excerpts), batches))
    frames = [frame for batch_frames in results for frame in batch_frames]
    if index:
        frames = [
            add_source_footer(frame, _source_label(index, slide, excerpts[number], slide_figures.get(number)))
            for frame, (number, slide) in zip(frames, numbered)
        ]

    latex = beamer_source(assemble_document(plan, frames, source_name if index else ""))
    if count_frames(latex) != slide_count:
        raise AppError(
            HTTPStatus.BAD_GATEWAY,
            f"Gemini returned {count_frames(latex)} frames instead of {slide_count}. Try generating again.",
        )
    images = {f"img{number}.png": figure.data for number, figure in slide_figures.items()}
    return Deck(latex, images)
