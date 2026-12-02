"""Turning retrieved chunks into prompt context, and checking what the model cites."""

from __future__ import annotations

from typing import Iterable

from deck_maker.rag.chunker import Chunk


def format_context(chunks: Iterable[Chunk]) -> str:
    """One labelled block per chunk, e.g. `[chunk: p12_c3] (page 12)\\n"..."`."""
    blocks = [f'[chunk: {c.chunk_id}] ({f"page {c.page}" if c.page else "pasted text"})\n"{c.text}"' for c in chunks]
    return "\n\n".join(blocks) if blocks else "(No matching passages were found in the document.)"


def verify_citations(cited: object, allowed: Iterable[str]) -> list[str]:
    """Keep only chunk ids the model actually saw, deduplicated in first-seen order.

    Anything else is a hallucinated citation and is dropped."""
    allowed_ids = set(allowed)
    if not isinstance(cited, list):
        return []
    valid: list[str] = []
    for item in cited:
        chunk_id = str(item).strip().removeprefix("chunk:").strip()
        if chunk_id in allowed_ids and chunk_id not in valid:
            valid.append(chunk_id)
    return valid


def page_label(pages: Iterable[int]) -> str:
    """Compact page list: [3, 4, 5, 9] -> 'pp. 3–5, 9'; [7] -> 'p. 7'."""
    numbers = sorted({p for p in pages if p})  # page 0 is pasted text, which has no pages
    if not numbers:
        return ""
    ranges: list[str] = []
    start = prev = numbers[0]
    for n in numbers[1:] + [None]:
        if n is not None and n == prev + 1:
            prev = n
            continue
        ranges.append(str(start) if start == prev else f"{start}–{prev}")
        if n is not None:
            start = prev = n
    prefix = "p." if len(numbers) == 1 else "pp."
    return f"{prefix} {', '.join(ranges)}"
