"""Embeddings and reranking, both local.

Groq has no embeddings endpoint, so the choice was a second hosted provider (another key, another
rate limit, another thing to be down during an incident) or local models. These are local, and
run through ONNX rather than torch: the two models together are about 150 MB of files and no
gigabyte of CUDA wheels, which is what makes them affordable on the 8 GB lab machine.

Two properties of the models the rest of the code depends on:

* **bge is asymmetric.** A query wants an instruction prefix and a document must not have one;
  `query_embed` applies it and `embed` does not. Embedding a query as though it were a document
  measurably hurts, and the failure is quiet -- results get slightly worse and nothing errors.
* **Output is L2-normalised**, so cosine distance and inner product agree, and pgvector's `<=>`
  is the right operator.

Both models load lazily and once. Loading costs a few seconds, so a process that never retrieves
anything -- the outbox worker, say -- never pays for it.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from firebreak import config

if TYPE_CHECKING:  # pragma: no cover
    from fastembed import TextEmbedding
    from fastembed.rerank.cross_encoder import TextCrossEncoder

log = logging.getLogger(__name__)

_embedder: TextEmbedding | None = None
_reranker: TextCrossEncoder | None = None
_lock = asyncio.Lock()


class EmbeddingUnavailable(RuntimeError):
    """The model could not be loaded. Retrieval falls back to lexical search."""


async def _load_embedder() -> TextEmbedding:
    global _embedder
    if _embedder is None:
        async with _lock:
            if _embedder is None:
                from fastembed import TextEmbedding

                log.info("loading embedding model", extra={"model": config.EMBEDDING_MODEL})
                # Loading reads files and builds an ONNX session: seconds of blocking CPU, so it
                # goes to a thread rather than stalling the event loop and every live SSE stream.
                _embedder = await asyncio.to_thread(TextEmbedding, config.EMBEDDING_MODEL)
    return _embedder


async def _load_reranker() -> TextCrossEncoder:
    global _reranker
    if _reranker is None:
        async with _lock:
            if _reranker is None:
                from fastembed.rerank.cross_encoder import TextCrossEncoder

                log.info("loading rerank model", extra={"model": config.RERANK_MODEL})
                _reranker = await asyncio.to_thread(TextCrossEncoder, config.RERANK_MODEL)
    return _reranker


async def embed_documents(texts: list[str]) -> list[list[float]]:
    """Embed passages. No instruction prefix: these are documents, not queries."""
    if not texts:
        return []
    model = await _load_embedder()
    vectors = await asyncio.to_thread(lambda: list(model.embed(texts)))
    return [v.tolist() for v in vectors]


async def embed_query(text: str) -> list[float]:
    """Embed one query, with whatever prefix the model expects."""
    model = await _load_embedder()
    vectors = await asyncio.to_thread(lambda: list(model.query_embed([text])))
    return vectors[0].tolist()


async def rerank(query: str, passages: list[str]) -> list[float]:
    """Score each passage against the query with the cross-encoder.

    Scores are logits, so they are negative, unbounded and comparable only with each other. Never
    threshold on an absolute value; sort by them and take the top k.
    """
    if not passages:
        return []
    model = await _load_reranker()
    return [float(s) for s in await asyncio.to_thread(lambda: list(model.rerank(query, passages)))]


async def warm() -> dict[str, bool]:
    """Load both models up front and report what worked.

    Called at startup so the first retrieval of an incident is not also the first model load.
    Failures are returned, not raised: no embeddings degrades retrieval to lexical-only, which is
    worse but is not nothing, and that is the same bargain the rest of the service makes.
    """
    out = {"embedding": False, "rerank": False}
    try:
        await _load_embedder()
        out["embedding"] = True
    except Exception as exc:  # noqa: BLE001
        log.warning("embedding model unavailable", extra={"error": str(exc)})
    try:
        await _load_reranker()
        out["rerank"] = True
    except Exception as exc:  # noqa: BLE001
        log.warning("rerank model unavailable", extra={"error": str(exc)})
    return out
