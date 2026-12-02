"""Figures embedded in a reference PDF, extracted with Poppler's pdfimages.

Only real figures are kept: masks, small icons and logos repeated across pages are skipped.
Each figure is paired with its caption ("Figure 3.2: ...") from the page text when there is one,
so the planner can choose the right figure for a slide.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path
import re
import subprocess
import tempfile

from deck_maker.config import executable_path

log = logging.getLogger("deck.rag")

MIN_SIDE = 150  # pixels; smaller images are icons or bullets
MIN_AREA = 60_000
MAX_ASPECT = 5.0  # wider or taller than 5:1 is a rule, banner or border
REPEAT_LIMIT = 3  # an image object on this many pages is a logo or decoration
MAX_FIGURES = 40
MAX_FIGURE_BYTES = 8 * 1024 * 1024

_CAPTION_RE = re.compile(r"^\s*((?:Figure|Fig\.?|Diagram|Chart|Plate)\s*\d+[\w.\-]*\s*[:.\-–]?\s*.*)$", re.I | re.M)


@dataclass(frozen=True)
class Figure:
    figure_id: str  # e.g. "fig3"
    page: int
    width: int
    height: int
    caption: str
    data: bytes  # PNG


@dataclass(frozen=True)
class ImageEntry:
    page: int
    num: int
    kind: str
    width: int
    height: int
    object_id: int


def parse_list(output: str) -> list[ImageEntry]:
    """Parse `pdfimages -list` output into entries (header and separator lines are skipped)."""
    entries = []
    for line in output.splitlines():
        cols = line.split()
        if len(cols) < 11 or not cols[0].isdigit():
            continue
        try:
            entries.append(ImageEntry(int(cols[0]), int(cols[1]), cols[2], int(cols[3]), int(cols[4]), int(cols[10])))
        except ValueError:
            continue
    return entries


def select_figures(entries: list[ImageEntry]) -> list[ImageEntry]:
    """Keep images that look like content figures, at most one per object, largest first per page."""
    pages_per_object: dict[int, set[int]] = {}
    for entry in entries:
        pages_per_object.setdefault(entry.object_id, set()).add(entry.page)

    chosen: list[ImageEntry] = []
    seen_objects: set[int] = set()
    for entry in entries:
        w, h = entry.width, entry.height
        if (
            entry.kind != "image"
            or min(w, h) < MIN_SIDE
            or w * h < MIN_AREA
            or max(w, h) / max(1, min(w, h)) > MAX_ASPECT
            or len(pages_per_object[entry.object_id]) >= REPEAT_LIMIT
            or entry.object_id in seen_objects
        ):
            continue
        seen_objects.add(entry.object_id)
        chosen.append(entry)
    return chosen[:MAX_FIGURES]


def captions_by_page(pages: list[tuple[int, str]]) -> dict[int, list[str]]:
    """Caption lines ("Figure 2: ...") found on each page, in reading order."""
    found: dict[int, list[str]] = {}
    for page, text in pages:
        lines = [re.sub(r"\s+", " ", m.group(1)).strip()[:160] for m in _CAPTION_RE.finditer(text)]
        if lines:
            found[page] = lines
    return found


def extract_figures(pdf_path: Path, pages: list[tuple[int, str]]) -> list[Figure]:
    """Extract content figures from a PDF on disk. Returns [] when pdfimages is unavailable or fails."""
    tool = executable_path("PDFIMAGES_PATH", "pdfimages")
    if not tool:
        return []
    try:
        listing = subprocess.run([tool, "-list", str(pdf_path)], capture_output=True, check=True, timeout=60)
        entries = parse_list(listing.stdout.decode("utf-8", "replace"))
        selected = select_figures(entries)
        if not selected:
            return []
        wanted = {(e.page, e.num) for e in selected}
        # A single-page run numbers its files from 0, so the k-th file of a page is the k-th
        # entry listed for that page (masks included, since they are written as files too).
        nums_by_page: dict[int, list[int]] = {}
        for entry in entries:
            nums_by_page.setdefault(entry.page, []).append(entry.num)
        files: dict[tuple[int, int], bytes] = {}
        with tempfile.TemporaryDirectory(prefix="deck-figures-") as directory:
            prefix = Path(directory) / "img"
            for page in sorted({e.page for e in selected}):
                subprocess.run(
                    [tool, "-png", "-p", "-f", str(page), "-l", str(page), str(pdf_path), str(prefix)],
                    capture_output=True,
                    check=True,
                    timeout=60,
                )
            # Files are named img-<page>-<position in this run>.png.
            for path in Path(directory).glob("img-*-*.png"):
                page, position = (int(part) for part in path.stem.split("-")[-2:])
                page_nums = nums_by_page.get(page, [])
                if position >= len(page_nums):
                    continue
                key = (page, page_nums[position])
                if key in wanted and path.stat().st_size <= MAX_FIGURE_BYTES:
                    files[key] = path.read_bytes()
    except (subprocess.SubprocessError, OSError, ValueError) as error:
        log.warning("Could not extract figures from the reference PDF: %s", error)
        return []

    captions = captions_by_page(pages)
    used_on_page: dict[int, int] = {}
    figures = []
    for entry in selected:
        data = files.get((entry.page, entry.num))
        if not data:
            continue
        # The n-th figure on a page gets the n-th caption on that page.
        index = used_on_page.get(entry.page, 0)
        used_on_page[entry.page] = index + 1
        page_captions = captions.get(entry.page, [])
        caption = page_captions[index] if index < len(page_captions) else ""
        figures.append(Figure(f"fig{len(figures) + 1}", entry.page, entry.width, entry.height, caption, data))
    return figures


def format_figures(figures: list[Figure]) -> str:
    """Figure list for the planner prompt."""
    return "\n".join(
        f"[figure: {f.figure_id}] (page {f.page}, {f.width}x{f.height}) {f.caption or 'no caption'}"
        for f in figures
    )
