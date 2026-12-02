"""Hybrid retrieval over one uploaded document: BM25 + dense vectors, fused with RRF.

The index lives in memory: one document is small enough that a vector database adds only
operational cost.
"""

from __future__ import annotations

from pathlib import Path
import tempfile
import threading
from typing import Callable

from deck_maker.rag.bm25 import BM25
from deck_maker.rag.chunker import Chunk
from deck_maker.rag.embeddings import Vector, cosine, embed_texts

FUSION_K = 60  # RRF constant
CANDIDATE_POOL = 20  # results each retriever contributes before fusion


class DocumentIndex:
    def __init__(self, chunks: list[Chunk], vectors: list[Vector] | None = None, embed_fn: Callable | None = None):
        self.chunks = chunks
        self.by_id = {chunk.chunk_id: chunk for chunk in chunks}
        self.bm25 = BM25([chunk.text for chunk in chunks])
        self.vectors = vectors if vectors and len(vectors) == len(chunks) else None
        self.embed_fn = embed_fn or embed_texts
        self.pdf: bytes | None = None  # kept so figures can be extracted on demand
        self.pages: list[tuple[int, str]] = []
        self._figures: list | None = None
        self._figures_lock = threading.Lock()

    def figures(self) -> list:
        """Content figures of the source PDF, extracted once on first use."""
        from deck_maker.rag.figures import extract_figures  # local import: only needed for image decks

        with self._figures_lock:
            if self._figures is None:
                self._figures = []
                if self.pdf:
                    with tempfile.TemporaryDirectory(prefix="deck-source-") as directory:
                        path = Path(directory) / "source.pdf"
                        path.write_bytes(self.pdf)
                        self._figures = extract_figures(path, self.pages)
            return self._figures

    @property
    def page_count(self) -> int:
        return len({chunk.page for chunk in self.chunks})

    def _embed_queries(self, queries: list[str]) -> list[Vector | None]:
        if self.vectors is None:
            return [None] * len(queries)
        vectors = self.embed_fn(queries, "RETRIEVAL_QUERY")
        return vectors if vectors and len(vectors) == len(queries) else [None] * len(queries)

    def _rank(self, query: str, query_vector: Vector | None, k: int) -> list[Chunk]:
        pool = max(CANDIDATE_POOL, k)
        fused: dict[int, float] = {}
        bm25_scores = self.bm25.scores(query)
        sparse = sorted((i for i, s in enumerate(bm25_scores) if s > 0), key=lambda i: -bm25_scores[i])
        for rank, i in enumerate(sparse[:pool], 1):
            fused[i] = fused.get(i, 0.0) + 1.0 / (FUSION_K + rank)
        if query_vector is not None and self.vectors is not None:
            dense_scores = [cosine(query_vector, v) for v in self.vectors]
            dense = sorted(range(len(dense_scores)), key=lambda i: -dense_scores[i])
            for rank, i in enumerate(dense[:pool], 1):
                fused[i] = fused.get(i, 0.0) + 1.0 / (FUSION_K + rank)
        ranked = sorted(fused, key=lambda i: -fused[i])
        return [self.chunks[i] for i in ranked[:k]]

    def search(self, query: str, k: int = 5) -> list[Chunk]:
        """Top-k chunks for one query."""
        return self._rank(query, self._embed_queries([query])[0], k)

    def search_many(self, queries: list[str], k: int = 5) -> list[list[Chunk]]:
        """Top-k chunks for each query, embedding all queries in one call."""
        vectors = self._embed_queries(queries)
        return [self._rank(q, v, k) for q, v in zip(queries, vectors)]

    def gather(self, queries: list[str], limit: int, per_query: int = 8) -> list[Chunk]:
        """Diverse context for a broad topic: round-robin over several queries' results, deduplicated,
        then returned in document order so the planner reads the material as the author wrote it."""
        results = self.search_many(queries, per_query)
        picked: dict[str, Chunk] = {}
        for rank in range(per_query):
            for hits in results:
                if rank < len(hits) and len(picked) < limit:
                    picked.setdefault(hits[rank].chunk_id, hits[rank])
        order = {chunk.chunk_id: i for i, chunk in enumerate(self.chunks)}
        return sorted(picked.values(), key=lambda chunk: order[chunk.chunk_id])
