"""Dense embeddings through the Gemini embedding API (replaces local sentence-transformers).

Uses the same GEMINI_API_KEY as generation, so no model download or GPU is needed. Embedding is
best-effort: any failure returns None and retrieval falls back to BM25 alone.
"""

from __future__ import annotations

import json
import logging
import math
import os
from typing import Callable
import urllib.error
import urllib.request
from urllib.parse import quote

log = logging.getLogger("deck.rag")

DEFAULT_EMBED_MODEL = "gemini-embedding-001"
DIMENSIONS = 768
BATCH_LIMIT = 100  # batchEmbedContents accepts up to 100 requests per call

Vector = list[float]


def normalise(vector: Vector) -> Vector:
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


def cosine(a: Vector, b: Vector) -> float:
    """Dot product of two already-normalised vectors."""
    return sum(x * y for x, y in zip(a, b))


def embed_texts(
    texts: list[str], task: str, urlopen_fn: Callable | None = None
) -> list[Vector] | None:
    """Embed texts for `task` (RETRIEVAL_DOCUMENT or RETRIEVAL_QUERY); None if unavailable."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or not texts or os.getenv("RAG_DENSE", "1").strip().lower() in ("0", "false", "off", "no"):
        return None
    urlopen = urlopen_fn or urllib.request.urlopen
    model = os.getenv("GEMINI_EMBED_MODEL") or DEFAULT_EMBED_MODEL
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:batchEmbedContents"

    vectors: list[Vector] = []
    try:
        for start in range(0, len(texts), BATCH_LIMIT):
            batch = texts[start : start + BATCH_LIMIT]
            payload = {
                "requests": [
                    {
                        "model": f"models/{model}",
                        "content": {"parts": [{"text": text}]},
                        "taskType": task,
                        "outputDimensionality": DIMENSIONS,
                    }
                    for text in batch
                ]
            }
            request = urllib.request.Request(
                url,
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                method="POST",
            )
            with urlopen(request, timeout=120) as response:
                result = json.load(response)
            embeddings = result.get("embeddings") or []
            if len(embeddings) != len(batch):
                raise ValueError("embedding count mismatch")
            vectors.extend(normalise(item["values"]) for item in embeddings)
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, TypeError) as error:
        log.warning("Dense embeddings unavailable, using BM25 only: %s", error)
        return None
    return vectors
