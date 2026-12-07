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
import hashlib
import json
import logging
import os
import re
import threading
import time
from typing import Callable
import urllib.error
import urllib.request
from urllib.parse import quote

from deck_maker import rag
from deck_maker.compiler import beamer_source
from deck_maker.content import (  # noqa: F401  (fit_frame, latex_escape and short_title are re-exported)
    TITLE_FIELDS,
    add_source_footer,
    fit_frame,
    latex_escape,
    normalize_content,
    normalize_slide,
    render_deck,
    short_title,
)
from deck_maker.config import DEFAULT_MODEL, MAX_SLIDES, MIN_SLIDES
from deck_maker import diagram as diagrams
from deck_maker.exceptions import AppError, RateLimitError
from deck_maker.trace import Trace

BATCH_SIZE = 5
MAX_PARALLEL_CALLS = 4
MAX_DIAGRAMS = 3  # model-drawn diagrams per generated deck


def count_frames(latex: str) -> int:
    """Count explicit \\begin{frame} occurrences in uncommented LaTeX."""
    uncommented = re.sub(r"(?<!\\)%[^\n]*", "", latex)
    return len(re.findall(r"\\begin\s*\{frame\}", uncommented))


def validate_request(brief: object, slide_count: object) -> str:
    """Check the brief and slide count, returning the stripped brief."""
    if not isinstance(brief, str) or not brief.strip() or len(brief) > 4000:
        raise AppError(HTTPStatus.BAD_REQUEST, "Enter a presentation brief of 1 to 4,000 characters.")
    if slide_count is None:
        return brief.strip()  # the planner chooses the count
    if type(slide_count) is not int or not MIN_SLIDES <= slide_count <= MAX_SLIDES:
        raise AppError(HTTPStatus.BAD_REQUEST, f"Choose between {MIN_SLIDES} and {MAX_SLIDES} slides.")
    return brief.strip()


# --------------------------------------------------------------------------- Gemini call


# --------------------------------------------------------------------------- LLM providers
#
# Calls go to a chain of providers. When one is rate limited (HTTP 429) or too busy, the next is
# tried, and a rate-limited provider is skipped until the wait it asked for has passed:
#   1. GEMINI_MODEL (main model)
#   2. Groq, when GROQ_API_KEY is set (GROQ_MODEL)
#   3. Alternate Gemini models (GEMINI_FALLBACK_MODELS, comma-separated).

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_GEMINI_FALLBACKS = "gemini-3.5-flash,gemini-3.1-flash-lite"
GROQ_MAX_TOKENS = 32000  # largest completion Groq's models accept
DEFAULT_COOLDOWN = 60.0  # seconds to skip a rate-limited provider when it gives no wait time
UNAVAILABLE_COOLDOWN = 600.0  # avoid requesting a missing model again for every writing batch
TRANSIENT = (500, 502, 503, 504)

_cooldowns: dict[str, float] = {}
_unavailable: dict[str, float] = {}
_cooldown_lock = threading.Lock()
_answered = threading.local()  # provider and model of this thread's last successful call
# Callables that receive one dict per provider attempt: provider, model, status ("ok",
# "rate_limited", "unavailable"), prompt_tokens, output_tokens. Used by evaluation scripts.
USAGE_HOOKS: list[Callable[[dict], None]] = []


def reset_rate_limits() -> None:
    with _cooldown_lock:
        _cooldowns.clear()
        _unavailable.clear()


def _provider_key(provider: dict) -> str:
    # Limits and availability belong to the credential as well as the model. A changed key
    # must not inherit a previous account's cooldown; never include the raw key in diagnostics.
    credential = hashlib.sha256(provider["key"].encode()).hexdigest()
    return f"{provider['provider']}:{provider['model']}:{credential}"


def _report(**event) -> None:
    for hook in list(USAGE_HOOKS):
        hook(event)


def llm_providers() -> list[dict]:
    """The configured provider chain, in order."""
    providers = []
    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key:
        providers.append({"provider": "gemini", "model": os.getenv("GEMINI_MODEL") or DEFAULT_MODEL, "key": gemini_key})
    groq_key = os.getenv("GROQ_API_KEY")
    if groq_key:
        providers.append({"provider": "groq", "model": os.getenv("GROQ_MODEL") or DEFAULT_GROQ_MODEL, "key": groq_key})
    if gemini_key:
        fallbacks = os.getenv("GEMINI_FALLBACK_MODELS", DEFAULT_GEMINI_FALLBACKS)
        seen = {providers[0]["model"]}
        for model in (m.strip() for m in fallbacks.split(",")):
            if model and model not in seen:
                seen.add(model)
                providers.append({"provider": "gemini", "model": model, "key": gemini_key})
    return providers


def _gemini_request(p: dict, system: str, user: str, json_output: bool, max_tokens: int, temperature: float):
    config: dict = {"maxOutputTokens": max_tokens, "temperature": temperature}
    if json_output:
        config["responseMimeType"] = "application/json"
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": config,
    }
    return urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{quote(p['model'], safe='')}:generateContent",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": p["key"]},
        method="POST",
    )


def _gemini_text(result: dict) -> tuple[str, dict]:
    candidates = result.get("candidates") or [{}]
    if candidates[0].get("finishReason") not in (None, "STOP"):
        raise AppError(
            HTTPStatus.BAD_GATEWAY,
            f"Gemini could not finish the response ({candidates[0].get('finishReason')}). Try again or use fewer slides.",
        )
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(
        part.get("text", "") for part in parts if isinstance(part.get("text"), str) and not part.get("thought")
    )
    usage = result.get("usageMetadata", {})
    return text, {"prompt_tokens": usage.get("promptTokenCount"), "output_tokens": usage.get("candidatesTokenCount")}


def _groq_request(p: dict, system: str, user: str, json_output: bool, max_tokens: int, temperature: float):
    payload: dict = {
        "model": p["model"],
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "max_tokens": min(max_tokens, GROQ_MAX_TOKENS),
        "temperature": temperature,
    }
    if json_output:
        payload["response_format"] = {"type": "json_object"}
    if p["model"].startswith("openai/gpt-oss"):
        payload["reasoning_effort"] = "low"  # reasoning model: keep thinking short, the task is writing
    return urllib.request.Request(
        GROQ_URL,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {p['key']}",
                 "User-Agent": "deck-maker/1.0"},
        method="POST",
    )


def _groq_text(result: dict) -> tuple[str, dict]:
    choice = (result.get("choices") or [{}])[0]
    if choice.get("finish_reason") not in (None, "stop"):
        raise AppError(
            HTTPStatus.BAD_GATEWAY,
            f"Groq could not finish the response ({choice.get('finish_reason')}). Try again or use fewer slides.",
        )
    usage = result.get("usage", {})
    text = (choice.get("message") or {}).get("content") or ""
    return text, {"prompt_tokens": usage.get("prompt_tokens"), "output_tokens": usage.get("completion_tokens")}


def _retry_after(error: urllib.error.HTTPError, body: str) -> float:
    """Seconds the provider asked us to wait, from Retry-After or Gemini's retryDelay."""
    header = (error.headers or {}).get("Retry-After") if error.headers else None
    try:
        if header:
            return max(1.0, float(header))
    except ValueError:
        pass
    match = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', body)
    return max(1.0, float(match.group(1))) if match else DEFAULT_COOLDOWN


class _RateLimited(Exception):
    pass


class _ModelUnavailable(Exception):
    pass


def _call_provider(p: dict, system: str, user: str, json_output: bool, max_tokens: int, temperature: float,
                   urlopen: Callable, sleep: Callable) -> str:
    build, parse = (_groq_request, _groq_text) if p["provider"] == "groq" else (_gemini_request, _gemini_text)
    name = "Groq" if p["provider"] == "groq" else "Gemini"
    max_attempts = 3
    for attempt in range(max_attempts):
        request = build(p, system, user, json_output, max_tokens, temperature)
        try:
            with urlopen(request, timeout=120) as response:
                result = json.load(response)
            break
        except urllib.error.HTTPError as error:
            body = error.read().decode(errors="replace") if error.fp else ""
            error.close()
            if error.code == 404:
                with _cooldown_lock:
                    _unavailable[_provider_key(p)] = time.monotonic() + UNAVAILABLE_COOLDOWN
                raise _ModelUnavailable(f"{name} {p['model']}: HTTP 404 (model unavailable)") from None
            if error.code in (429, 413):
                # 413 is Groq's "request larger than your per-minute token limit": also a quota limit.
                wait = _retry_after(error, body) if error.code == 429 else DEFAULT_COOLDOWN
                with _cooldown_lock:
                    _cooldowns[_provider_key(p)] = time.monotonic() + wait
                raise _RateLimited(f"{name} {p['model']}: HTTP {error.code}") from None
            if error.code in TRANSIENT and attempt < max_attempts - 1:
                sleep(2 ** (attempt + 1))
                continue
            if error.code in TRANSIENT or p["provider"] == "groq":
                # Groq is a fallback: any error there (bad JSON, unknown model) moves on to the next model.
                raise _RateLimited(f"{name} {p['model']}: HTTP {error.code}") from None
            hint = {
                400: "Check the request and configured model.",
                401: "Check the API key.",
                403: "Check the API key and its permissions.",
                404: "The configured model is unavailable for this API key.",
            }.get(error.code, "Try again later.")
            raise AppError(HTTPStatus.BAD_GATEWAY, f"{name} returned HTTP {error.code} for {p['model']}. {hint}") from None
        except (urllib.error.URLError, TimeoutError):
            if attempt < max_attempts - 1:
                sleep(2 ** (attempt + 1))
                continue
            raise _RateLimited(f"Could not reach {name}") from None
    try:
        text, usage = parse(result)
    except AppError as error:  # cut off (token limit, safety stop): another model may finish it
        raise _RateLimited(f"{name} {p['model']}: {error.message}") from None
    if not text.strip():
        raise _RateLimited(f"{name} {p['model']}: empty response")
    _report(provider=p["provider"], model=p["model"], status="ok", **usage)
    _answered.value = (p["provider"], p["model"])
    return text


def last_model() -> tuple[str, str]:
    """(provider, model) that answered this thread's most recent call_gemini."""
    return getattr(_answered, "value", ("", ""))


def skipped_models() -> list[str]:
    """Models this thread's most recent call_gemini passed over (rate limited or failing)."""
    return list(getattr(_answered, "skipped", []))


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
    """Make one LLM call through the provider chain and return the answer text.

    (The name is kept for compatibility: the first provider is Gemini.)"""
    urlopen = urlopen_fn or urllib.request.urlopen
    sleep = sleep_fn or time.sleep
    providers = llm_providers()
    if not providers:
        raise AppError(HTTPStatus.SERVICE_UNAVAILABLE, "Set GEMINI_API_KEY (or GROQ_API_KEY) in .env to generate decks.")

    failures = []
    _answered.value, _answered.skipped = ("", ""), failures
    for p in providers:
        key = _provider_key(p)
        with _cooldown_lock:
            if _unavailable.get(key, 0) > time.monotonic():
                failures.append(f"{p['model']} (model unavailable)")
                continue
            if _cooldowns.get(key, 0) > time.monotonic():
                failures.append(f"{p['model']} (rate limited)")
                continue
        try:
            return _call_provider(p, system, user, json_output, max_tokens, temperature, urlopen, sleep)
        except _ModelUnavailable as reason:
            _report(provider=p["provider"], model=p["model"], status="unavailable", reason=str(reason))
            failures.append(str(reason))
        except _RateLimited as reason:
            _report(provider=p["provider"], model=p["model"], status="rate_limited", reason=str(reason))
            failures.append(str(reason))
    raise RateLimitError(
        HTTPStatus.TOO_MANY_REQUESTS,
        "Every AI model is rate limited or unavailable right now (" + "; ".join(failures) + "). "
        "Check your API quotas and configured model names. Per-minute limits need a cooldown; "
        "daily quotas need a reset or a quota increase. Configure GROQ_API_KEY for a separate provider.",
    )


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
      "image": "2-4 word encyclopedia-style image search phrase naming the slide's concrete subject, or empty string",
      "diagram": "One sentence describing a simple labelled boxes-and-arrows diagram of this slide, or empty string"
    }
  ],
  "references": ["3 to 6 real sources for further reading, e.g. 'Author, Title (Publisher, Year)'"]
}

RULES FOR THE SLIDES ARRAY:
- It must contain EXACTLY the number of slides requested in the message, or, when the message lets you \
choose, the number that best fits the topic and material. The title slide is generated \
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
- "diagram" is non-empty only when the slide explains a process, cycle, sequence of steps, hierarchy, \
architecture or cause-and-effect chain that a simple labelled diagram shows better than a photo. Name the \
boxes and arrows, e.g. "Cycle: light reactions -> ATP and NADPH -> Calvin cycle -> glucose". Use it on at \
most 3 slides. When "diagram" is set, "image" is "". Agenda and summary slides always use "".
- Plain text only in JSON (no LaTeX, no Markdown).

RULES FOR "references" (shown on a References slide after Key Takeaways):
- List only real, well-known sources you are certain exist: standard textbooks with their authors,
  seminal papers, official documentation, standards bodies or major encyclopedias. Give author(s),
  title and year or publisher where known. Never invent a source, author, year or URL; list fewer
  (or none) rather than guess.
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
- "references": list only works the document itself cites (its own bibliography or named sources) that
  the slides draw on, copied as written in the passages; otherwise []. The document is cited automatically.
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
                "diagram": str(slide.get("diagram", "") or "").strip(),
            }
        )
    plan["slides"] = slides
    plan["covered"] = plan.get("covered") is not False
    refs = plan.get("references")
    plan["references"] = [
        " ".join(str(r).split())[:200] for r in refs if isinstance(r, (str, int, float)) and str(r).strip()
    ][:MAX_REFERENCES] if isinstance(refs, list) else []
    for key in ("title", "subtitle", "audience", "objective", "refined_brief"):
        plan[key] = str(plan.get(key, "") or "").strip()
    return plan


MAX_REFERENCES = 6
AUTO_CONTENT_SLIDES = (6, 20)  # range the planner picks from when no slide count is given
AUTO_PLANNING_ESTIMATE = 12  # content slides assumed when sizing retrieval for an automatic count


def plan_deck(
    brief: str,
    content_slides: int | None,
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
    if content_slides is None:
        low, high = AUTO_CONTENT_SLIDES
        count_line = (
            f"Number of content slides: choose it yourself, between {low} and {high}, to fit how much "
            "the topic (and any material below) supports. Do not pad with filler."
        )
    else:
        count_line = f"Number of content slides required in the slides array: {content_slides}"
    user = f"{count_line}\n\nUser's presentation request:\n{brief}"
    if context is not None:
        user += f"\n\nPASSAGES FROM THE USER'S DOCUMENT:\n\n{rag.format_context(context)}"
    if figures:
        user += f"\n\nFIGURES IN THE USER'S DOCUMENT:\n{rag.format_figures(figures)}"
    tokens = min(60000, 2000 + (content_slides or AUTO_CONTENT_SLIDES[1]) * 450)
    try:
        plan = _parse_plan(call(system, user, json_output=True, max_tokens=tokens))
    except AppError as error:
        if error.status != HTTPStatus.BAD_GATEWAY:
            raise
        plan = _parse_plan(call(system, user, json_output=True, max_tokens=tokens))  # one more try
    if context is not None and not plan["covered"]:
        raise AppError(
            HTTPStatus.UNPROCESSABLE_ENTITY,
            "The uploaded PDF does not seem to cover this topic. Check the topic or upload a different document.",
            code=OFF_TOPIC,
        )
    if content_slides is None:
        low, high = AUTO_CONTENT_SLIDES
        if len(plan["slides"]) < MIN_SLIDES - 1:
            raise AppError(HTTPStatus.BAD_GATEWAY, "The model planned too few slides. Try generating again.")
        content_slides = min(len(plan["slides"]), high, MAX_SLIDES - 1)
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
        slide["diagram"] = ""


# --------------------------------------------------------------------------- Stage 2: write

WRITER_INSTRUCTIONS = r"""You are an expert presentation author and subject-matter teacher. You write the content of
slides for a professional 16:9 deck from a slide plan. Layout and styling are applied automatically: you write
CONTENT only, as JSON.

OUTPUT: one JSON object, exactly this shape, with one entry per requested FRAME, in the same order:
{"slides": [{"frame": <frame number>, "title": "<slide title>", "blocks": [<block>, ...]}]}

BLOCK TYPES (use 1-3 blocks per slide):
- {"type": "bullets", "items": [{"text": "...", "children": ["...", "..."]}]}   (children optional, at most 2)
- {"type": "numbered", "items": [{"text": "...", "children": []}]}            (ordered steps)
- {"type": "text", "text": "..."}                                              (one short paragraph)
- {"type": "box", "style": "definition" | "example" | "alert", "title": "...", "text": "..."}
- {"type": "table", "header": ["...", "..."], "rows": [["...", "..."]]}         (at most 4 columns, 5 rows)
- {"type": "equation", "latex": "a^2 + b^2 = c^2"}                             (LaTeX math only, no $ or \[ \])

TEXT RULES
- Plain text. Put the key term of each bullet in **double asterisks**. Write inline math as $...$ with LaTeX
  inside, e.g. $\\frac{1}{2}mv^2$. Use $...$ for Greek letters, arrows and math symbols ($\\alpha$,
  $\\rightarrow$, $\\leq$) instead of Unicode symbols. No other LaTeX, no Markdown headings, no HTML.
- Math may use only standard amsmath/amssymb commands (\\frac, \\sqrt, \\sum, \\int, \\vec, \\mathbf, \\text,
  Greek letters, ...) and the environments pmatrix, bmatrix, vmatrix, cases, aligned. Never use \\SI, \\si,
  \\unit, \\degree, \\ce or other package commands: write units as text ($9.8\\,\\text{m/s}^2$) and degrees
  as $^\\circ$. Use & and \\\\ only inside those environments. Formulas outside these rules are shown as plain text.
- This is JSON: escape every backslash as \\ and every double quote inside text as \".

CONTENT - RICH, SPECIFIC, EXPERT
- Expand every planned key point into clear, informative content. Explain mechanisms, causes, steps and
  consequences, not just labels. Each bullet is a complete, specific statement (about 10-22 words).
- Pick blocks that suit the planned layout:
  * concept: 4-6 bullets, optionally a "definition" box.
  * process / timeline: a numbered list of 4-6 steps, each with what happens and why.
  * comparison: a table with 3-5 rows, or bullets contrasting the options.
  * example / case_study: an "example" box with a concrete worked example or real case, plus 2-3 bullets.
  * data: a table or an equation with a one-line text interpretation.
  * agenda: a numbered list of the deck's main sections (use the outline provided).
  * summary: 5-6 concrete takeaways as bullets, optionally an "alert" box with the single key message.
- Use well-established facts, standard formulas and named real-world examples. Do not invent statistics,
  quotes or citations.

FIT ON THE SLIDE
- A slide holds about 90-120 words. Stay within that budget.
- A frame marked "image: yes" shares the slide with a picture: use 3-4 bullets, at most one child, no table.
"""

GROUNDED_WRITER_INSTRUCTIONS = r"""
SOURCE DOCUMENT MODE
- Each FRAME comes with SOURCE EXCERPTS from the user's document. Base every fact, number, definition,
  formula and example on those excerpts. You may rephrase, simplify and explain, but do not add facts,
  figures or examples that are not in the excerpts.
- Keep the document's terminology and notation. Do not mention chunk ids or page numbers: source
  references are added to each slide automatically.
"""


def _slide_spec(number: int, slide: dict, include_images: bool, excerpts: list[rag.Chunk] | None = None) -> str:
    lines = [f"FRAME {number}: {slide['title']}", f"  layout: {slide['layout']}"]
    lines += [f"  - {point}" for point in slide["key_points"]]
    if slide["detail"]:
        lines.append(f"  detail to include: {slide['detail']}")
    if include_images and (slide["image"] or slide.get("diagram")):
        lines.append(f"  image: yes ({slide['image'] or 'diagram: ' + slide['diagram']})")
    if excerpts:
        lines.append("  SOURCE EXCERPTS for this frame:")
        lines += [f'    ({_where(c)}) "{c.text}"' for c in excerpts]
    return "\n".join(lines)


def _where(chunk: rag.Chunk) -> str:
    return f"page {chunk.page}" if chunk.page else "pasted text"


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


def parse_written_slides(text: str, expected: int) -> list[dict]:
    """Slides from the writer's JSON, each normalized; fewer than expected means the answer was incomplete."""
    try:
        data = json.loads(_clean_json(text))
    except json.JSONDecodeError:
        return []
    raw = _find_slides(data)
    if raw and all(isinstance(s.get("frame"), int) for s in raw):
        raw.sort(key=lambda s: s["frame"])  # misplaced brackets can reorder slides; frames fix that
    written = [normalize_slide(s) for s in raw]
    return [s for s in written if s["blocks"]][:expected]


def _find_slides(data: object) -> list[dict]:
    """Every slide object in the answer, wherever it sits. Models sometimes misplace a bracket,
    e.g. [{"slides": [slide 7]}, slide 8], so slides are collected from any depth."""
    if isinstance(data, dict):
        if isinstance(data.get("blocks"), list):
            return [data]
        return [slide for value in data.values() for slide in _find_slides(value)]
    if isinstance(data, list):
        return [slide for item in data for slide in _find_slides(item)]
    return []


def write_batch(
    plan: dict,
    batch: list[tuple[int, dict]],
    include_images: bool,
    call: Callable[..., str],
    excerpts: dict[int, list[rag.Chunk]] | None = None,
) -> list[dict]:
    """Stage 2: write the content of one batch of planned slides.

    `excerpts` maps frame numbers to the document passages that frame must be written from."""
    system = WRITER_INSTRUCTIONS + (GROUNDED_WRITER_INSTRUCTIONS if excerpts is not None else "")
    specs = "\n\n".join(
        _slide_spec(n, slide, include_images, (excerpts or {}).get(n)) for n, slide in batch
    )
    user = (
        f"{_deck_context(plan)}\n\n"
        f"Write exactly {len(batch)} slides, one for each FRAME below, in this order:\n\n{specs}"
    )
    tokens = min(32000, 1500 + len(batch) * 1400)
    written: list[dict] = []
    for attempt in range(2):
        prompt = user if not attempt else user + (
            f"\n\nYour previous answer contained {len(written)} usable slides. "
            f"Return exactly {len(batch)} slides, each with at least one block."
        )
        written = parse_written_slides(call(system, prompt, json_output=True, max_tokens=tokens), len(batch))
        if len(written) == len(batch):
            return written
    raise AppError(
        HTTPStatus.BAD_GATEWAY,
        f"Gemini wrote {len(written)} slides instead of {len(batch)} for slides "
        f"{batch[0][0]}-{batch[-1][0]}. Try generating again.",
    )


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


def _source_label(
    index: rag.DocumentIndex, slide: dict, excerpts: list[rag.Chunk], figure: rag.Figure | None = None
) -> str:
    if slide["layout"] in ("agenda", "summary"):
        return ""
    cited = [index.by_id[cid] for cid in slide["sources"] if cid in index.by_id]
    pages = [chunk.page for chunk in (cited or excerpts[:2])] + ([figure.page] if figure else [])
    return rag.page_label(pages)


_GENERIC_BRIEF_WORDS = frozenset("""
slide slides presentation presentations deck decks make create build prepare generate write summary summarise
summarize summarising summarizing overview notes note document documents text chapter chapters lecture lectures
students student class course about explain explaining introduction intro basic basics using based from this that
these those with into onto their there here what which should would could please give main points topic topics
detailed simple short long cover covering include including focus audience pages page paper section sections
""".split())


def off_topic(brief: str, index: rag.DocumentIndex) -> bool:
    """True when fewer than half of the brief's distinctive words occur in the source material.

    A cheap guard before planning: the model is asked to flag uncovered topics too, but with short
    material it sometimes writes a deck about the material instead ("The Roman Empire" from notes
    on photosynthesis). Two or more distinctive words are needed, so generic requests ("make slides
    from these notes") are never rejected. Words match on their first five letters."""
    words = {w.lower() for w in re.findall(r"[^\W\d_]{4,}", brief)} - _GENERIC_BRIEF_WORDS
    if len(words) < 2:
        return False
    source = " ".join(chunk.text for chunk in index.chunks).lower()
    hits = sum(1 for word in words if word[:5] in source)
    return hits * 2 < len(words)


@dataclass
class Deck:
    latex: str
    content: dict  # editable slide content; see deck_maker.content
    images: dict[str, bytes] = field(default_factory=dict)  # e.g. {"img4.png": <figure from the PDF>}
    diagrams: list[str] = field(default_factory=list)  # image names of model-drawn diagrams, e.g. ["img3"]
    warning: str = ""  # set when the deck is incomplete (the AI rate limit was hit while writing)
    partial: bool = False
    trace: Trace | None = None  # step-by-step log of this generation


def generate_latex(*args, **kwargs) -> str:
    """Generate a complete Beamer document (see generate_deck); returns only the LaTeX."""
    return generate_deck(*args, **kwargs).latex


def _title_content(plan: dict, title_page: dict | None, based_on: str) -> dict:
    """Deck title fields: the user's own title page details win over the planned title."""
    page = title_page if isinstance(title_page, dict) else {}
    return {
        "title": str(page.get("title") or "").strip() or plan["title"],
        "subtitle": str(page.get("subtitle") or "").strip() or plan["subtitle"],
        "titlePage": {field: page.get(field, "") for field in TITLE_FIELDS if field != "basedOn"} | {"basedOn": based_on},
    }


def generate_deck(
    brief: object,
    slide_count: object,
    include_images: bool = False,
    urlopen_fn: Callable | None = None,
    sleep_fn: Callable | None = None,
    source_pdf: bytes | None = None,
    source_name: str = "",
    index: rag.DocumentIndex | None = None,
    source_text: str | None = None,
    title_page: dict | None = None,
    trace: Trace | None = None,
    allow_off_topic: bool = False,
) -> Deck:
    """Generate an editable deck with exactly `slide_count` slides (title slide included).
    With `slide_count=None` the planner chooses how many slides the topic needs.

    With `source_pdf`, `source_text` or a prebuilt `index` the deck is grounded in that material:
    the topic is retrieved from it, slides are written only from retrieved passages, and slides
    from a PDF show the pages they came from. Pasted text longer than the planner's budget is
    searched the same way, so it never has to fit in one prompt. With images on, a PDF's own
    figures are placed on matching slides and returned in `Deck.images`; other image slides keep
    an image query for web search. `title_page` fills the title slide (presenters, course, ...).

    When the topic is not in the source material an AppError with code "off_topic" is raised, so the
    user can be asked; with `allow_off_topic` the deck is written from general knowledge instead.
    A References slide follows the closing slide when there is a source or the planner cited works.

    If every AI model becomes rate limited while slides are being written, the slides already
    written are kept and the deck ends with a Key Takeaways slide built from them (`Deck.partial`
    and `Deck.warning` say so). Each step is logged to `trace`; when no trace is passed in, one is
    made and saved to TRACE_DIR before returning (the caller saves a trace it passed in)."""
    own_trace = trace is None
    trace = trace or Trace(topic=brief if isinstance(brief, str) else "")
    try:
        deck = _generate_deck(
            brief, slide_count, include_images, urlopen_fn, sleep_fn, source_pdf, source_name, index,
            source_text, title_page, trace, allow_off_topic,
        )
    except AppError as error:
        trace.status = "failed"
        trace.note((99, 0), "Result", f"Generation stopped with an error:\n\n> {error.message}")
        if own_trace:
            trace.save()
        error.trace = trace
        raise
    trace.status = "partial (rate limited)" if deck.partial else "complete"
    trace.warning = deck.warning
    if own_trace:
        trace.save()
    return deck


def _traced_call(trace: Trace, step: tuple, label: str, urlopen_fn, sleep_fn) -> Callable[..., str]:
    """An LLM call function that logs its prompt, answer and model to the trace."""

    def call(system: str, user: str, **kwargs) -> str:
        entry = trace.begin_call(step, label, system, user, bool(kwargs.get("json_output")))
        try:
            answer = call_gemini(system, user, urlopen_fn=urlopen_fn, sleep_fn=sleep_fn, **kwargs)
        except AppError as error:
            trace.end_call(entry, error=error.message)
            raise
        provider, model = last_model()
        skipped = skipped_models()
        if skipped:
            model += f" (after skipping: {'; '.join(skipped)})"
        trace.end_call(entry, response=answer, provider=provider, model=model)
        return answer

    return call


def _plan_markdown(plan: dict) -> str:
    lines = [
        f"- **Title:** {plan['title']}",
        f"- **Subtitle:** {plan['subtitle']}",
        f"- **Audience:** {plan['audience']}",
        f"- **Objective:** {plan['objective']}",
        f"- **Refined brief:** {plan['refined_brief']}",
        "",
        "| # | Slide | Layout | Key points | Picture / diagram |",
        "|---|---|---|---|---|",
    ]
    cell = lambda text: str(text).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    for number, slide in enumerate(plan["slides"], 2):
        visual = slide["figure"] and f"figure {slide['figure']}" or slide["diagram"] and f"diagram: {slide['diagram']}" or slide["image"]
        lines.append(
            f"| {number} | {cell(slide['title'])} | {slide['layout']} | "
            f"{'<br>'.join(cell(p) for p in slide['key_points'])} | {cell(visual)} |"
        )
    return "\n".join(lines)


def _slides_markdown(content: dict) -> str:
    lines = [f"**{content['title']}**" + (f": {content['subtitle']}" if content.get("subtitle") else ""), ""]
    for number, slide in enumerate(content["slides"], 2):
        lines.append(f"{number}. **{slide['title']}**")
        for block in slide["blocks"]:
            kind = block.get("type")
            if kind in ("bullets", "numbered"):
                lines += [f"    - {item.get('text', '')}" for item in block.get("items", [])]
            elif kind == "table":
                lines.append(f"    - table: {' / '.join(block.get('header', []))} ({len(block.get('rows', []))} rows)")
            elif kind == "equation":
                lines.append(f"    - equation: ${block.get('latex', '')}$")
            else:
                title = f"{block.get('title')}: " if block.get("title") else ""
                lines.append(f"    - {kind}: {title}{block.get('text', '')}")
        if slide.get("image"):
            lines.append(f"    - image: {slide['image'].get('query', '')}")
    return "\n".join(lines)


def takeaways_slide(written: list[dict], title: str = "Key Takeaways") -> dict:
    """A closing summary built from the slides that were written, without calling the model:
    one takeaway per slide (its first bullet or sentence), at most five, spread over the deck."""
    points = []
    for slide in written:
        first = ""
        for block in slide["blocks"]:
            if block.get("type") in ("bullets", "numbered") and block.get("items"):
                first = block["items"][0].get("text", "")
            elif block.get("type") in ("text", "box"):
                first = block.get("text", "")
            if first:
                break
        if first:
            first = re.split(r"(?<=[.!?])\s+", first.strip())[0]
            heading = re.sub(r"\*\*", "", slide["title"]).strip()
            points.append(first if first.startswith("**") else f"**{heading}:** {first}")
    if len(points) > 5:
        step = len(points) / 5
        points = [points[int(i * step)] for i in range(5)]
    if not points:
        points = ["Review the slides above for the main ideas of this topic."]
    return normalize_slide({"title": title, "blocks": [{"type": "bullets", "items": [{"text": p} for p in points]}]})


def references_slide(references: list[str], source: str = "", pages: list[int] | None = None,
                     web_images: bool = False) -> dict | None:
    """The closing References slide: the source document (with the pages the slides used), works the
    planner cited, and where web pictures came from. None when there is nothing to list."""
    items = []
    if source:
        label = rag.page_label(pages) if pages else ""
        items.append(f"**{source}**" + (f" ({label})" if label else "") + ": the material this deck is built from.")
    items += references
    if not items:
        return None
    if web_images:
        items.append("Pictures: Wikimedia Commons and other open-licence sources, credited on each slide.")
    return normalize_slide({"title": "References", "blocks": [{"type": "numbered", "items": [{"text": t} for t in items]}]})


OFF_TOPIC = "off_topic"
OFF_TOPIC_WARNING = (
    "The topic is not in your source material, so this deck was written from general knowledge "
    "and is not grounded in your document."
)


def _generate_deck(
    brief, slide_count, include_images, urlopen_fn, sleep_fn, source_pdf, source_name, index, source_text,
    title_page, trace: Trace, allow_off_topic: bool = False,
) -> Deck:
    brief = validate_request(brief, slide_count)
    trace.topic = brief
    request_lines = [
        "**Topic typed by the user:**", "", f"> {brief}".replace("\n", "\n> "), "",
        f"- **Slides requested:** {slide_count if slide_count is not None else 'automatic (the planner chooses)'}",
        f"- **Pictures:** {'on' if include_images else 'off'}",
        f"- **Source material:** " + (
            f"PDF `{source_name or 'uploaded document'}` ({len(source_pdf):,} bytes)" if source_pdf
            else f"pasted text ({len(source_text):,} characters)" if source_text
            else "prebuilt index" if index else "none (general knowledge)"
        ),
        f"- **Provider chain:** {', '.join(p['provider'] + ' / ' + p['model'] for p in llm_providers()) or 'none'}",
    ]
    trace.note((1, 0), "1. Request", "\n".join(request_lines))

    def call_for(step: tuple, label: str) -> Callable[..., str]:
        return _traced_call(trace, step, label, urlopen_fn, sleep_fn)

    # allow_off_topic is sent after the user was told the topic is not in their material and chose
    # to go on: the deck is written from general knowledge, so the material is not read again.
    outside = allow_off_topic
    if outside:
        source_pdf = source_text = index = None
        trace.note((2, 1), "### Topic not in the source", "The user was told the topic is not in their "
                   "material and chose to continue, so the deck is written from general knowledge.")
    elif index is None and source_pdf:
        index = rag.build_index(source_pdf)
    elif index is None and source_text:
        index = rag.build_text_index(source_text)

    def not_in_source(reason: str) -> AppError:
        """The browser asks the user, and sends the request again with allow_off_topic if they agree."""
        return AppError(HTTPStatus.UNPROCESSABLE_ENTITY, reason, code=OFF_TOPIC)

    context = None
    if index and off_topic(brief, index):  # word check: no model call, answers in about a second
        raise not_in_source("Your source material does not mention this topic.")
    if index:
        context = planning_context(index, brief, (slide_count or AUTO_PLANNING_ESTIMATE + 1) - 1)
        if not context:
            raise not_in_source("Nothing in your source material matches this topic.")
    figures = index.figures() if index and include_images else []
    if index:
        trace.note((2, 0), "2. Source retrieval", "\n".join([
            f"- **Passages in the document index:** {len(index.chunks)}",
            f"- **Passages given to the planner:** {len(context)} "
            f"({', '.join(c.chunk_id for c in context[:40])}{', ...' if len(context) > 40 else ''})",
            f"- **Figures found in the PDF:** {len(figures)}",
        ]))

    trace.note((3, 0), "3. Planning", "The topic is expanded into a refined brief and a slide-by-slide outline.")
    plan = plan_deck(brief, slide_count - 1 if slide_count is not None else None, call_for((3, 0), "Planning"),
                     context, figures)  # raises with code off_topic when the planner finds no coverage
    trace.note((3, 1), "### Plan (parsed and checked)", _plan_markdown(plan))
    slide_count = len(plan["slides"]) + 1
    numbered = list(enumerate(plan["slides"], 2))
    figure_by_id = {f.figure_id: f for f in figures}
    slide_figures = {n: figure_by_id[s["figure"]] for n, s in numbered if s["figure"] in figure_by_id}
    excerpts = slide_excerpts(index, numbered) if index else None
    batches = [numbered[i : i + BATCH_SIZE] for i in range(0, len(numbered), BATCH_SIZE)]
    trace.note((4, 0), "4. Writing", f"{len(numbered)} slides are written in {len(batches)} batch(es) of up to "
               f"{BATCH_SIZE}, up to {MAX_PARALLEL_CALLS} at a time.")

    def write(batch: list[tuple[int, dict]]) -> list[dict] | RateLimitError:
        label = f"Writing slides {batch[0][0]}-{batch[-1][0]}"
        try:
            return write_batch(plan, batch, include_images, call_for((4, batch[0][0]), label), excerpts)
        except RateLimitError as error:
            return error  # keep what the other batches wrote

    with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL_CALLS, len(batches))) as pool:
        results = list(pool.map(write, batches))

    kept = [  # (frame number, planned slide, written slide)
        (number, planned, slide)
        for batch, result in zip(batches, results) if not isinstance(result, RateLimitError)
        for (number, planned), slide in zip(batch, result)
    ]
    limited = [result for result in results if isinstance(result, RateLimitError)]
    warning = ""
    if limited:
        if not any(planned["layout"] != "agenda" for _, planned, _ in kept):
            raise limited[0]  # nothing worth showing was written
        summary_written = kept[-1][0] == numbered[-1][0]
        if not summary_written:
            content_slides = [slide for _, planned, slide in kept if planned["layout"] != "agenda"]
            closing = numbered[-1][1]
            title = closing["title"] if closing["layout"] == "summary" else "Key Takeaways"
            kept.append((numbered[-1][0], {**closing, "image": "", "diagram": "", "figure": "", "layout": "summary"},
                         takeaways_slide(content_slides, title)))
        agenda = [(n, p, s) for n, p, s in kept if p["layout"] == "agenda"]
        for _, _, slide in agenda:  # the agenda lists only the slides that exist
            items = [{"text": s["title"]} for _, p, s in kept if p["layout"] != "agenda"]
            slide["blocks"] = normalize_slide({"title": slide["title"], "blocks": [{"type": "numbered", "items": items}]})["blocks"]
        missing = len(numbered) - len(kept)
        warning = (
            f"The AI models hit their rate limit while writing, so {len(kept) + 1} of {slide_count} planned slides "
            f"were made ({missing} skipped). The deck ends with Key Takeaways from the slides that were written. "
            "Generate again later for the full deck."
        )
        trace.note((4, 9999), "### Writing stopped early (rate limit)", "\n".join([
            f"> {limited[0].message}", "",
            f"- **Slides written:** {', '.join(str(n) for n, _, _ in kept[: len(kept) - (not summary_written)])}",
            f"- **Slides skipped:** {', '.join(str(n) for n, _ in numbered if n not in {k[0] for k in kept})}",
            "- " + ("The planned summary slide was written." if summary_written
                    else "A Key Takeaways slide was built from the written slides (no model call)."),
        ]))
        slide_count = len(kept) + 1

    drawn = {}
    if include_images and not limited and diagrams.diagrams_available():
        written_by_number = {n: s for n, _, s in kept}
        wanted = [(n, p) for n, p, _ in kept if p["diagram"] and n not in slide_figures][:MAX_DIAGRAMS]
        if wanted:
            trace.note((5, 0), "5. Diagrams", f"Drawing {len(wanted)} diagram(s) as TikZ, compiled to PNG.")
        drawn = _draw_diagrams(wanted, written_by_number, plan["title"],
                               lambda n: call_for((5, n), f"Diagram for slide {n}"), trace)

    # Image names follow the frame each slide ends up on (image search reads titles by frame).
    frame_of = {number: frame for frame, (number, _, _) in enumerate(kept, 2)}
    slides = []
    for number, planned, slide in kept:
        image = None
        if include_images and number in drawn:
            image = {"name": f"img{frame_of[number]}", "query": planned["diagram"]}
        elif include_images and (planned["image"] or planned["diagram"]):
            # A diagram that could not be drawn falls back to a picture search on the slide title.
            image = {"name": f"img{frame_of[number]}", "query": planned["image"] or planned["title"]}
        slide.update(
            title=slide["title"] or planned["title"],
            image=image,
            source=_source_label(index, planned, excerpts[number], slide_figures.get(number)) if index else "",
        )
        slides.append(slide)

    if outside:
        based_on = ""
    elif source_text and not source_pdf:
        based_on = "pasted text"
    elif index:
        based_on = source_name or "uploaded document"
    else:
        based_on = ""
    used_pages = sorted({
        chunk.page for _, planned, _ in kept for cid in planned["sources"]
        if index and (chunk := index.by_id.get(cid)) and chunk.page
    }) if source_pdf and index else []
    web_images = include_images and any(s["image"] for s in slides)
    closing = references_slide(plan["references"], based_on, used_pages, web_images)
    if closing and len(slides) < MAX_SLIDES - 1:
        slides.append(closing)
        slide_count += 1
    if outside:
        warning = " ".join(filter(None, [OFF_TOPIC_WARNING, warning]))
    content = normalize_content({**_title_content(plan, title_page, based_on), "slides": slides})
    latex = beamer_source(render_deck(content))
    if count_frames(latex) != slide_count:
        raise AppError(
            HTTPStatus.BAD_GATEWAY,
            f"The deck has {count_frames(latex)} slides instead of {slide_count}. Try generating again.",
        )
    images = {f"img{frame_of[n]}.png": figure.data for n, figure in slide_figures.items() if n in frame_of}
    images.update({f"img{frame_of[n]}.png": png for n, png in drawn.items()})
    trace.note((7, 0), "7. Final deck", "\n".join([
        f"{slide_count} slides (title slide included).", "",
        _slides_markdown(content), "",
        "<details><summary>Generated LaTeX</summary>", "", _fence_latex(latex), "", "</details>",
    ]))
    return Deck(latex, content, images, [f"img{frame_of[n]}" for n in sorted(drawn)],
                warning=warning, partial=bool(limited), trace=trace)


def _fence_latex(latex: str) -> str:
    return "```latex\n" + latex.rstrip() + "\n```"


def _draw_diagrams(
    wanted: list[tuple[int, dict]], written: dict[int, dict], deck_title: str,
    call_for: Callable[[int], Callable[..., str]], trace: Trace | None = None,
) -> dict[int, bytes]:
    """PNG diagrams for the planned slides that asked for one; slides whose diagram fails are left out."""
    if not wanted:
        return {}

    def draw(item: tuple[int, dict]) -> tuple[int, bytes | None]:
        number, planned = item
        try:
            png, _code = diagrams.generate_diagram(
                planned["diagram"], diagrams.slide_summary(written.get(number)), deck_title, call_for(number)
            )
            return number, png
        except AppError as error:
            logging.getLogger("deck.diagram").warning("Diagram for slide %s failed: %s", number, error.message)
            if trace:  # each model call above says "ok": the failure is in compiling what it drew
                trace.note((5, number, 1), f"### Diagram for slide {number} failed",
                           f"> {error.message}\n\nThe slide falls back to a picture search on its title or image phrase.")
            return number, None

    with ThreadPoolExecutor(max_workers=2) as pool:
        return {number: png for number, png in pool.map(draw, wanted) if png}

