"""PDF text extraction, page by page, with Poppler's pdftotext.

Unlike a whole-document dump, pages are kept separate so every chunk knows the page it came
from and slides can cite "p. 12". pdftotext ships with Poppler, which the app already needs.
"""

from __future__ import annotations

from http import HTTPStatus
from pathlib import Path
import re
import subprocess
import tempfile

from deck_maker.compiler import ensure_pdf
from deck_maker.config import MAX_SOURCE_PAGES, executable_path
from deck_maker.exceptions import AppError


def clean_page_text(text: str) -> str:
    """Normalise extracted text: rejoin hyphenated line breaks and collapse whitespace."""
    text = text.replace("\r", "")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # "infor-\nmation" -> "information"
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_pages(raw: str) -> list[tuple[int, str]]:
    """Split pdftotext output on form feeds into (page_number, text), skipping empty pages."""
    pages = raw.split("\f")
    return [(number, cleaned) for number, page in enumerate(pages, 1) if (cleaned := clean_page_text(page))]


def extract_pages(pdf: bytes) -> list[tuple[int, str]]:
    """Return the text of each non-empty page as (page_number, text)."""
    ensure_pdf(pdf)
    tool = executable_path("PDFTOTEXT_PATH", "pdftotext")
    if not tool:
        raise AppError(HTTPStatus.SERVICE_UNAVAILABLE, "Install Poppler (pdftotext) to build decks from a PDF.")

    with tempfile.TemporaryDirectory(prefix="deck-source-") as directory:
        path = Path(directory) / "source.pdf"
        path.write_bytes(pdf)
        try:
            result = subprocess.run(
                [tool, "-enc", "UTF-8", "-f", "1", "-l", str(MAX_SOURCE_PAGES), str(path), "-"],
                timeout=120,
                capture_output=True,
                check=True,
            )
        except subprocess.TimeoutExpired as error:
            raise AppError(HTTPStatus.UNPROCESSABLE_ENTITY, "Reading the PDF timed out.") from error
        except subprocess.CalledProcessError as error:
            raise AppError(
                HTTPStatus.UNPROCESSABLE_ENTITY, "Could not read the PDF. Check that it opens and has no password."
            ) from error
        except OSError as error:
            raise AppError(503, "pdftotext could not start. Check PDFTOTEXT_PATH.") from error

    pages = split_pages(result.stdout.decode("utf-8", errors="replace"))
    if sum(len(text) for _, text in pages) < 200:
        raise AppError(
            HTTPStatus.UNPROCESSABLE_ENTITY,
            "The PDF has almost no selectable text (it may be scanned images). Use a text-based PDF.",
        )
    return pages
