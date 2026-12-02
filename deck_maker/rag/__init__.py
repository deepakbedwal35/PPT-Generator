"""Retrieval-augmented generation over a user's PDF.

Pipeline: PDF -> pages (pdftotext) -> page-aware chunks -> BM25 + Gemini embeddings
-> hybrid search fused with RRF -> grounded context with verifiable chunk citations.
Figures embedded in the PDF (pdfimages) can be placed on slides instead of web images.

Public API:
    build_index(pdf_bytes) -> DocumentIndex
"""

from __future__ import annotations

from collections import OrderedDict
import hashlib
from http import HTTPStatus
import threading
from typing import Callable

from deck_maker.exceptions import AppError
from deck_maker.rag.chunker import Chunk, chunk_pages
from deck_maker.rag.embeddings import embed_texts
from deck_maker.rag.extract import extract_pages
from deck_maker.rag.figures import Figure, format_figures
from deck_maker.rag.grounding import format_context, page_label, verify_citations
from deck_maker.rag.retriever import DocumentIndex

__all__ = ["Chunk", "DocumentIndex", "Figure", "format_figures", "build_index", "build_text_index", "format_context", "page_label", "verify_citations"]

_CACHE_SIZE = 4
_cache: OrderedDict[str, DocumentIndex] = OrderedDict()
_cache_lock = threading.Lock()


def _cached(key: str, build: Callable[[], DocumentIndex], use_cache: bool) -> DocumentIndex:
    """Recent documents are cached, so regenerating a deck from the same source does not re-embed it."""
    if use_cache:
        with _cache_lock:
            if key in _cache:
                _cache.move_to_end(key)
                return _cache[key]
    index = build()
    if use_cache:
        with _cache_lock:
            _cache[key] = index
            while len(_cache) > _CACHE_SIZE:
                _cache.popitem(last=False)
    return index


def build_index(pdf: bytes, embed_fn: Callable | None = None) -> DocumentIndex:
    """Extract, chunk and index a PDF."""
    embed = embed_fn or embed_texts

    def build() -> DocumentIndex:
        pages = extract_pages(pdf)
        chunks = chunk_pages(pages)
        index = DocumentIndex(chunks, embed([chunk.text for chunk in chunks], "RETRIEVAL_DOCUMENT"), embed_fn=embed)
        index.pdf, index.pages = pdf, pages
        return index

    return _cached("pdf:" + hashlib.sha256(pdf).hexdigest(), build, embed_fn is None)


def build_text_index(text: str, embed_fn: Callable | None = None) -> DocumentIndex:
    """Chunk and index pasted text. Its chunks have page 0 ("pasted text") and ids like t_c4."""
    embed = embed_fn or embed_texts

    def build() -> DocumentIndex:
        chunks = [Chunk(f"t_c{i}", 0, c.text) for i, c in enumerate(chunk_pages([(0, text)]))]
        if not chunks:
            raise AppError(
                HTTPStatus.UNPROCESSABLE_ENTITY,
                "The pasted text is too short to build slides from. Add it to the topic instead.",
            )
        return DocumentIndex(chunks, embed([chunk.text for chunk in chunks], "RETRIEVAL_DOCUMENT"), embed_fn=embed)

    return _cached("text:" + hashlib.sha256(text.encode()).hexdigest(), build, embed_fn is None)
