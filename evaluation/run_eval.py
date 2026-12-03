"""Run the deck-generator evaluation cases one at a time and record automatic metrics.

    python3 evaluation/run_eval.py                 # every case not finished yet
    python3 evaluation/run_eval.py --only T01 M02  # just these
    python3 evaluation/run_eval.py --force --only T01
    python3 evaluation/run_eval.py --recheck       # recompute metrics from saved outputs, no API calls

Each case writes evaluation/results/<id>/: main.tex (themed, as compiled), content.json, deck.pdf,
slides/*.png, sheets/*.png (contact sheets for review), images/, compile.log, metrics.json.
A case with metrics.json is finished and skipped on the next run, so the script is resumable.
Generation calls are paced to stay under the Gemini free tier (15 requests and 250K tokens per minute).
The app's own code is used unchanged; API keys are never printed.
"""

from __future__ import annotations

import argparse
from collections import deque
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import unicodedata

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
os.environ["RAG_DENSE"] = "0"  # the embedding quota is tiny: BM25 only

from deck_maker import generator  # noqa: E402
from deck_maker.compiler import beamer_source, drop_missing_graphics, safe_filename  # noqa: E402
from deck_maker.config import load_environment  # noqa: E402
from deck_maker.content import latex_escape, safe_math  # noqa: E402
from deck_maker.converter import convert_pdf  # noqa: E402
from deck_maker.exceptions import AppError  # noqa: E402
from deck_maker.image_search import fetch_slide_images_with_credits  # noqa: E402
from deck_maker.content import render_deck  # noqa: E402
from deck_maker.server import apply_image_credits, clear_missing_images  # noqa: E402
from scripts.render_theme_previews import apply_theme  # noqa: E402

CASES = HERE / "cases.json"
RESULTS = HERE / "results"
THEMES = {t["id"]: t["latex"] for t in json.loads((ROOT / "frontend/src/lib/themes.json").read_text())}

RPM_BUDGET = 13  # stay under 15 requests/minute
TPM_BUDGET = 200_000  # stay under 250K tokens/minute
WINDOW = 60.0

# --------------------------------------------------------------------------- usage + pacing

_events: list[dict] = []
_events_lock = threading.Lock()
_history: deque[tuple[float, int]] = deque()  # (time, tokens) of every provider attempt


def _hook(event: dict) -> None:
    event = {**event, "t": time.time()}
    tokens = (event.get("prompt_tokens") or 0) + (event.get("output_tokens") or 0)
    with _events_lock:
        _events.append(event)
        _history.append((time.monotonic(), tokens))


generator.USAGE_HOOKS.append(_hook)


def estimate(case: dict) -> tuple[int, int]:
    """Rough calls and tokens a case needs (planner + one writer call per 5 slides)."""
    slides = case["slideCount"] - 1
    calls = 1 + math.ceil(slides / generator.BATCH_SIZE)
    tokens = (20_000 + 2_500 * slides) if case["source"] != "none" else (3_000 + 1_200 * slides)
    return calls, tokens


def wait_for_budget(case: dict) -> float:
    calls, tokens = estimate(case)
    calls, tokens = min(calls, RPM_BUDGET), min(tokens, TPM_BUDGET)
    waited = 0.0
    while True:
        now = time.monotonic()
        with _events_lock:
            while _history and now - _history[0][0] > WINDOW:
                _history.popleft()
            used_calls, used_tokens = len(_history), sum(t for _, t in _history)
        if used_calls + calls <= RPM_BUDGET and used_tokens + tokens <= TPM_BUDGET:
            return waited
        time.sleep(2)
        waited += 2


# --------------------------------------------------------------------------- compiling


def compile_with_log(latex: str, images: dict[str, bytes]) -> tuple[bytes | None, str]:
    """Compile like deck_maker.compiler.compile_latex (same flags, two passes), but keep the log."""
    images = {safe_filename(n): d for n, d in images.items()}
    latex = drop_missing_graphics(beamer_source(latex), set(images))
    with tempfile.TemporaryDirectory(prefix="eval-compile-") as d:
        folder = Path(d)
        (folder / "main.tex").write_text(latex, encoding="utf-8")
        for name, data in images.items():
            (folder / name).write_bytes(data)
        for _ in range(2):
            result = subprocess.run(
                ["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "-file-line-error",
                 "main.tex"], cwd=folder, capture_output=True, timeout=300)
            if result.returncode:
                break
        log = (folder / "main.log").read_text(encoding="utf-8", errors="replace") if (folder / "main.log").exists() else ""
        pdf = (folder / "main.pdf").read_bytes() if not result.returncode and (folder / "main.pdf").exists() else None
    return pdf, log


def frame_lines(latex: str) -> list[int]:
    """Line number (1-based) where each frame starts; index 0 is the title frame."""
    return [latex[: m.start()].count("\n") + 1 for m in re.finditer(r"\\begin\{frame\}", latex)]


def frame_of_line(line: int, starts: list[int]) -> int:
    """Slide number (1-based) containing a line."""
    number = 0
    for i, start in enumerate(starts, 1):
        if start <= line:
            number = i
    return number


def overfull(log: str, starts: list[int]) -> list[dict]:
    found = []
    for m in re.finditer(r"Overfull \\([hv])box \(([\d.]+)pt too (?:wide|high)\)[^\n]*?lines? (\d+)", log):
        found.append({"kind": m.group(1) + "box", "pt": float(m.group(2)), "slide": frame_of_line(int(m.group(3)), starts)})
    return found


def pdf_pages(pdf: Path) -> int:
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    m = re.search(r"Pages:\s+(\d+)", out)
    return int(m.group(1)) if m else 0


def render_slides(pdf: Path, folder: Path) -> list[Path]:
    slides = folder / "slides"
    shutil.rmtree(slides, ignore_errors=True)
    slides.mkdir()
    subprocess.run(["pdftoppm", "-png", "-scale-to", "960", str(pdf), str(slides / "s")], check=True, timeout=300)
    return sorted(slides.glob("s-*.png"))


def contact_sheets(pngs: list[Path], folder: Path, per_sheet: int = 6, width: int = 720) -> None:
    """Two-column grids of slides for quick visual review."""
    from PIL import Image, ImageDraw

    sheets = folder / "sheets"
    shutil.rmtree(sheets, ignore_errors=True)
    sheets.mkdir()
    for start in range(0, len(pngs), per_sheet):
        group = [Image.open(p).convert("RGB") for p in pngs[start: start + per_sheet]]
        height = round(width * group[0].height / group[0].width)
        rows = math.ceil(len(group) / 2)
        sheet = Image.new("RGB", (2 * width + 30, rows * (height + 30) + 10), "white")
        draw = ImageDraw.Draw(sheet)
        for i, img in enumerate(group):
            x, y = 10 + (i % 2) * (width + 10), 10 + (i // 2) * (height + 30)
            sheet.paste(img.resize((width, height)), (x, y + 20))
            draw.text((x, y + 4), f"slide {start + i + 1}", fill="red")
        sheet.save(sheets / f"sheet-{start // per_sheet + 1}.png")


# --------------------------------------------------------------------------- content metrics

_WORD = re.compile(r"[^\W_][\w'\-]*", re.U)


def slide_text(slide: dict) -> str:
    parts = [slide.get("title", "")]
    for block in slide["blocks"]:
        if block["type"] in ("bullets", "numbered"):
            for item in block["items"]:
                parts += [item["text"], *item["children"]]
        elif block["type"] == "text":
            parts.append(block["text"])
        elif block["type"] == "box":
            parts += [block["title"], block["text"]]
        elif block["type"] == "table":
            parts += block["header"] + [c for r in block["rows"] for c in r]
    return " ".join(parts)


def math_stats(content: dict) -> dict:
    """Inline $...$ math and equation blocks, and how many fall back to plain text."""
    inline_total = inline_fail = eq_total = eq_fail = 0
    failed: list[str] = []
    for slide in content["slides"]:
        texts = slide_text(slide)
        for m in re.finditer(r"(?<!\\)\$([^$]+)\$", texts):
            inline_total += 1
            if safe_math(m.group(1)) is None:
                inline_fail += 1
                failed.append(m.group(1)[:120])
        for block in slide["blocks"]:
            if block["type"] == "equation":
                eq_total += 1
                if safe_math(block["latex"]) is None:
                    eq_fail += 1
                    failed.append(block["latex"][:120])
    return {"inline": inline_total, "inlineFallback": inline_fail, "equations": eq_total, "equationFallback": eq_fail,
            "failedSamples": failed[:8]}


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"[\s\-–—]+", "", text).lower()


def _printable(text: str) -> str:
    return "".join(ch for ch in text if 0x20 <= ord(ch) < 0x7F or 0xA0 <= ord(ch) <= 0x17F or ch == "\n")


def title_checks(content: dict, case: dict, page1: str) -> dict:
    """Is each title-page value visible on slide 1? 'partial' = shown only after dropping characters pdflatex cannot print."""
    shown = _norm(page1)
    page = content["titlePage"]
    wanted = {"title": content["title"], "subtitle": content["subtitle"]}
    for field in ("course", "guide", "department", "institution", "date", "basedOn"):
        wanted[field] = page.get(field, "")
    for i, name in enumerate([p for p in page.get("presenters", "").split("\n") if p], 1):
        wanted[f"presenter{i}"] = name
    result = {}
    for field, value in wanted.items():
        if not value:
            continue
        full, printable = _norm(value), _norm(_printable(value))
        if full and full in shown:
            result[field] = "shown"
        elif printable and printable in shown:
            result[field] = "partial"
        else:
            result[field] = "missing"
    requested = case.get("titlePage") or {}
    for field in ("title", "subtitle"):
        if requested.get(field) and content.get(field) != requested[field]:
            result[field + "Override"] = "ignored"
    return result


def source_checks(content: dict, source_pages: int) -> dict:
    labels = []
    missing = []
    out_of_range = []
    for number, slide in enumerate(content["slides"], 2):
        label = slide.get("source", "")
        if not label:
            missing.append(number)
            continue
        labels.append(label)
        pages = [int(x) for x in re.findall(r"\d+", label)]
        if any(p < 1 or p > source_pages for p in pages):
            out_of_range.append(number)
    return {"withFooter": len(labels), "withoutFooter": missing, "outOfRange": out_of_range, "labels": labels}


# --------------------------------------------------------------------------- one case


def load_source(case: dict) -> dict:
    if case["source"] == "pdf":
        path = HERE / case["file"]
        return {"source_pdf": path.read_bytes(), "source_name": path.name}
    if case["source"] == "text":
        return {"source_text": (HERE / case["file"]).read_text(encoding="utf-8")}
    return {}


def generate(case: dict, folder: Path) -> dict:
    """Generate the deck (as the server's /api/latex does) and save main.tex, content.json and images."""
    deck = generator.generate_deck(
        case["brief"], case["slideCount"], include_images=case["includeImages"],
        title_page=case.get("titlePage"), **load_source(case),
    )
    latex, images, web = deck.latex, {}, {}
    requested_images = sum(1 for s in deck.content["slides"] if s["image"])
    if case["includeImages"]:
        taken = {int(name[3:].split(".")[0]) for name in deck.images}
        web, credits = fetch_slide_images_with_credits(latex, skip=taken)
        images = {**web, **deck.images}
        apply_image_credits(deck.content, credits)
        clear_missing_images(deck.content, images)
        latex = render_deck(deck.content)
    elif clear_missing_images(deck.content, images):
        latex = render_deck(deck.content)
    latex = apply_theme(latex, THEMES[case["theme"]])
    (folder / "main.tex").write_text(latex, encoding="utf-8")
    (folder / "content.json").write_text(json.dumps(deck.content, indent=1, ensure_ascii=False), encoding="utf-8")
    img_dir = folder / "images"
    shutil.rmtree(img_dir, ignore_errors=True)
    img_dir.mkdir()
    for name, data in images.items():
        (img_dir / name).write_bytes(data)
    drawn = deck.diagrams
    credited = sum(1 for s in deck.content["slides"] if s["image"] and s["image"]["credit"])
    return {"requested": requested_images, "pdfFigures": len(deck.images) - len(drawn), "diagrams": len(drawn),
            "web": len(web), "found": len(images), "credited": credited}


def analyse(case: dict, folder: Path, metrics: dict) -> None:
    """Compile and measure a generated deck (no API calls; also used by --recheck)."""
    latex = (folder / "main.tex").read_text(encoding="utf-8")
    content = json.loads((folder / "content.json").read_text(encoding="utf-8"))
    images = {p.name: p.read_bytes() for p in (folder / "images").glob("*")} if (folder / "images").exists() else {}
    starts = frame_lines(drop_missing_graphics(latex, set(images)))

    pdf, log = compile_with_log(latex, images)
    (folder / "compile.log").write_text(log, encoding="utf-8")
    metrics["compiles"] = pdf is not None
    if pdf is None:
        m = re.search(r"^.*:\d+: .*$|^! .*$", log, re.M)
        metrics["compileError"] = m.group(0) if m else log[-500:]
        return
    deck_pdf = folder / "deck.pdf"
    deck_pdf.write_bytes(pdf)
    pages = pdf_pages(deck_pdf)
    metrics["pages"] = pages
    metrics["pagesMatch"] = pages == case["slideCount"]
    metrics["overfull"] = overfull(log, starts)

    # Slides that only fit thanks to Beamer's shrink option: compile once without it.
    unshrunk, ulog = compile_with_log(latex.replace(",shrink=1]", "]").replace("[shrink=1]", ""), images)
    needed = {}
    for o in overfull(ulog, starts):
        if o["kind"] == "vbox":
            needed[o["slide"]] = max(needed.get(o["slide"], 0), o["pt"])
    usable = 218.0  # approx. text height of a 16:9 Beamer frame in pt (Madrid, 11pt)
    metrics["shrunkSlides"] = {str(k): {"overflowPt": round(v, 1), "approxScale": round(usable / (usable + v), 2)}
                               for k, v in sorted(needed.items())}
    metrics["smallFontSlides"] = [i + 1 for i, f in enumerate(re.split(r"\\begin\{frame\}", latex)[1:])
                                  if re.search(r"\\(small|footnotesize)\b", f[:400])]

    words = [len(_WORD.findall(slide_text(s))) for s in content["slides"]]
    metrics["wordsPerSlide"] = words
    metrics["avgWords"] = round(sum(words) / len(words), 1) if words else 0
    metrics["sparseSlides"] = [n for n, (w, s) in enumerate(zip(words, content["slides"]), 2)
                               if w < 30 and not s["image"] and not any(b["type"] in ("table", "equation") for b in s["blocks"])]
    metrics["emptySlides"] = [n for n, s in enumerate(content["slides"], 2) if not s["blocks"]]
    metrics["denseSlides"] = [n for n, w in enumerate(words, 2) if w > 140]
    metrics["blockTypes"] = {}
    for s in content["slides"]:
        for b in s["blocks"]:
            metrics["blockTypes"][b["type"]] = metrics["blockTypes"].get(b["type"], 0) + 1
    metrics["math"] = math_stats(content)
    metrics["textbackslashInLatex"] = latex.count(r"\$\textbackslash{}") + latex.count(r"\textbackslash{}")
    metrics["droppedCharsInTitle"] = sum(1 for ch in content["title"] + content["subtitle"] if _printable(ch) != ch)
    # Characters latex_escape drops (pdflatex cannot print them): e.g. Devanagari, CJK, Greek letters in text are mapped.
    letters = [ch for s in content["slides"] for ch in slide_text(s) + content["title"] if ch.isalpha()]
    dropped = [ch for ch in letters if latex_escape(ch) == ""]
    metrics["droppedLetterRatio"] = round(len(dropped) / len(letters), 3) if letters else 0.0

    page1 = subprocess.run(["pdftotext", "-f", "1", "-l", "1", str(deck_pdf), "-"], capture_output=True).stdout.decode("utf-8", "replace")
    metrics["titlePage"] = title_checks(content, case, page1)
    metrics["deckTitle"] = content["title"]
    if case["source"] == "pdf":
        metrics["sources"] = source_checks(content, pdf_pages(HERE / case["file"]))
    elif case["source"] == "text":
        metrics["sources"] = {"basedOn": content["titlePage"].get("basedOn")}

    try:
        _, pptx = convert_pdf(pdf)
        metrics["pptxBytes"] = len(pptx)
    except AppError as error:
        metrics["pptxError"] = error.message

    pngs = render_slides(deck_pdf, folder)
    contact_sheets(pngs, folder)


def verdict(case: dict, metrics: dict) -> str:
    expect = case["expect"]
    if expect["status"] == "error":
        if metrics["status"] == "error" and metrics.get("code") == expect.get("code"):
            return "pass"
        return "fail"
    if metrics["status"] != "ok" or not metrics.get("compiles") or not metrics.get("pagesMatch"):
        return "fail"
    if metrics.get("droppedLetterRatio", 0) > 0.2:
        return "fail"  # compiles, but most text is invisible
    return "pass"


def run_case(case: dict) -> dict:
    folder = RESULTS / case["id"]
    folder.mkdir(parents=True, exist_ok=True)
    metrics: dict = {"id": case["id"], "group": case["group"], "requested": case["slideCount"], "theme": case["theme"]}
    waited = wait_for_budget(case)
    metrics["pacingWaitS"] = waited
    with _events_lock:
        first = len(_events)
    generator.reset_rate_limits()
    started = time.time()
    try:
        metrics["images"] = generate(case, folder)
        metrics["status"] = "ok"
    except AppError as error:
        metrics.update(status="error", code=int(error.status), message=error.message)
    except Exception as error:  # noqa: BLE001  (record anything unexpected)
        metrics.update(status="error", code=None, message=f"{type(error).__name__}: {error}",
                       traceback=traceback.format_exc()[-2000:])
    metrics["generateSeconds"] = round(time.time() - started, 1)
    with _events_lock:
        events = _events[first:]
    metrics["calls"] = [{k: e.get(k) for k in ("provider", "model", "status", "prompt_tokens", "output_tokens", "reason")}
                        for e in events]
    metrics["okCalls"] = sum(1 for e in events if e["status"] == "ok")
    metrics["promptTokens"] = sum(e.get("prompt_tokens") or 0 for e in events)
    metrics["outputTokens"] = sum(e.get("output_tokens") or 0 for e in events)
    models: dict[str, int] = {}
    for e in events:
        if e["status"] == "ok":
            models[e["model"]] = models.get(e["model"], 0) + 1
    metrics["modelsUsed"] = models
    metrics["rateLimitedEvents"] = sum(1 for e in events if e["status"] != "ok")
    if metrics["status"] == "ok":
        t = time.time()
        analyse(case, folder, metrics)
        metrics["analyseSeconds"] = round(time.time() - t, 1)
    metrics["verdict"] = verdict(case, metrics)
    (folder / "metrics.json").write_text(json.dumps(metrics, indent=1, ensure_ascii=False), encoding="utf-8")
    return metrics


def summary_line(m: dict) -> str:
    if m["status"] != "ok":
        return f"{m['id']:5s} {m['verdict']:4s} error {m.get('code')}: {m.get('message', '')[:110]}"
    return (f"{m['id']:5s} {m['verdict']:4s} pages {m.get('pages')}/{m['requested']} calls {m['okCalls']} "
            f"tok {m['promptTokens']}+{m['outputTokens']} {m['generateSeconds']}s models {m['modelsUsed']} "
            f"shrunk {len(m.get('shrunkSlides', {}))} overfull {len(m.get('overfull', []))} "
            f"mathFallback {m.get('math', {}).get('inlineFallback', 0)}+{m.get('math', {}).get('equationFallback', 0)}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", help="case ids to run")
    parser.add_argument("--force", action="store_true", help="rerun finished cases")
    parser.add_argument("--recheck", action="store_true", help="recompute metrics from saved outputs (no API calls)")
    args = parser.parse_args()
    load_environment()
    os.environ["RAG_DENSE"] = "0"
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    if args.only:
        cases = [c for c in cases if c["id"] in set(args.only)]
    RESULTS.mkdir(exist_ok=True)
    for case in cases:
        done = RESULTS / case["id"] / "metrics.json"
        if args.recheck:
            if done.exists():
                metrics = json.loads(done.read_text(encoding="utf-8"))
                if metrics["status"] == "ok":
                    analyse(case, RESULTS / case["id"], metrics)
                    metrics["verdict"] = verdict(case, metrics)
                    done.write_text(json.dumps(metrics, indent=1, ensure_ascii=False), encoding="utf-8")
                print(summary_line(metrics), flush=True)
            continue
        if done.exists() and not args.force:
            print(f"{case['id']:5s} skip (finished)", flush=True)
            continue
        print(f"{case['id']:5s} running: {case['slideCount']} slides, source={case['source']}, images={case['includeImages']}", flush=True)
        metrics = run_case(case)
        print(summary_line(metrics), flush=True)


if __name__ == "__main__":
    main()
