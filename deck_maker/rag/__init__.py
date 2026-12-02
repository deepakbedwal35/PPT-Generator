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
import threading
from typing import Callable

from deck_maker.rag.chunker import Chunk, chunk_pages
from deck_maker.rag.embeddings import embed_texts
from deck_maker.rag.extract import extract_pages
from deck_maker.rag.figures import Figure, format_figures
from deck_maker.rag.grounding import format_context, page_label, verify_citations
from deck_maker.rag.retriever import DocumentIndex

__all__ = ["Chunk", "DocumentIndex", "Figure", "format_figures", "build_index", "format_context", "page_label", "verify_citations"]

_CACHE_SIZE = 4
_cache: OrderedDict[str, DocumentIndex] = OrderedDict()
_cache_lock = threading.Lock()


def build_index(pdf: bytes, embed_fn: Callable | None = None) -> DocumentIndex:
    """Extract, chunk and index a PDF. Recent documents are cached, so regenerating a deck from
    the same file does not re-embed it."""
    key = hashlib.sha256(pdf).hexdigest()
    with _cache_lock:
        if key in _cache and embed_fn is None:
            _cache.move_to_end(key)
            return _cache[key]

    embed = embed_fn or embed_texts
    pages = extract_pages(pdf)
    chunks = chunk_pages(pages)
    vectors = embed([chunk.text for chunk in chunks], "RETRIEVAL_DOCUMENT")
    index = DocumentIndex(chunks, vectors, embed_fn=embed)
    index.pdf, index.pages = pdf, pages

    if embed_fn is None:
        with _cache_lock:
            _cache[key] = index
            while len(_cache) > _CACHE_SIZE:
                _cache.popitem(last=False)
    return index
