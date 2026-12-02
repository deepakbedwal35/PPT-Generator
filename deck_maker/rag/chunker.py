"""Recursive, page-aware text chunking.

Same strategy as a recursive character splitter (paragraph -> line -> sentence -> word), without
the dependency. Chunks never cross pages, so each carries an exact page number and an id like
`p12_c3` (page 12, third chunk on that page) that the model can cite.
"""

from __future__ import annotations

from dataclasses import dataclass

CHUNK_SIZE = 1200
CHUNK_OVERLAP = 200
SEPARATORS = ("\n\n", "\n", ". ", " ")


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    page: int
    text: str


def _split(text: str, size: int, separators: tuple[str, ...]) -> list[str]:
    """Break text into pieces no longer than `size`, preferring the coarsest separator."""
    if len(text) <= size:
        return [text]
    if not separators:
        return [text[i : i + size] for i in range(0, len(text), size)]
    sep, rest = separators[0], separators[1:]
    if sep not in text:
        return _split(text, size, rest)
    pieces: list[str] = []
    for part in text.split(sep):
        part = part + sep if sep.strip() else part  # keep sentence-ending ". "
        pieces.extend(_split(part, size, rest) if len(part) > size else [part])
    return pieces


def _merge(pieces: list[str], size: int, overlap: int, joiner: str = " ") -> list[str]:
    """Greedily pack pieces into chunks of up to `size`, carrying `overlap` characters forward."""
    chunks: list[str] = []
    current = ""
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            continue
        candidate = f"{current}{joiner}{piece}" if current else piece
        if len(candidate) <= size:
            current = candidate
            continue
        if current:
            chunks.append(current)
            tail = current[-overlap:] if overlap else ""
            tail = tail[tail.find(" ") + 1 :] if " " in tail else tail  # start the overlap on a word
            current = f"{tail}{joiner}{piece}" if tail and len(tail) + len(piece) < size else piece
        else:
            current = piece
    if current:
        chunks.append(current)
    return chunks


def split_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Split one page's text into overlapping chunks."""
    return _merge(_split(text, size, SEPARATORS), size, overlap)


def chunk_pages(
    pages: list[tuple[int, str]], size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP
) -> list[Chunk]:
    """Chunk every page, tagging each chunk with its page and a citable id."""
    chunks = []
    for page, text in pages:
        for index, piece in enumerate(split_text(text, size, overlap)):
            if len(piece) >= 40:  # drop running headers, page numbers and other fragments
                chunks.append(Chunk(f"p{page}_c{index}", page, piece))
    return chunks
