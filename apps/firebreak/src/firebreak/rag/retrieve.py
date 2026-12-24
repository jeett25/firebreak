"""Hybrid retrieval: two searches, fused by rank, reranked, then nudged by context.

The pipeline, and why each step is there:

1. **Lexical and dense search in parallel.** Each finds what the other misses. Lexical finds
   `paymentUnreachable` because it is a literal token; dense finds "checkout is throwing 500s" in
   a document that only says "error ratio".
2. **Reciprocal Rank Fusion.** The two arms produce numbers that cannot be compared --
   `ts_rank_cd` is a small positive float whose scale depends on document length, cosine
   similarity is bounded differently and, as measured on this corpus, sits in a narrow band around
   0.6 for everything. Normalising them against each other needs knowing both distributions. RRF
   never asks: it scores by *position*, so calibration is not required and one arm returning
   wildly scaled numbers cannot swamp the other.
3. **Context weighting**, applied before the rerank rather than after. A neighbour service's
   document is down-weighted and a recent postmortem up-weighted, which changes *which* documents
   the reranker is asked to read. Applying it afterwards would reorder an answer the reranker had
   already judged, which is the wrong way round: the reranker is the better judge, so give it the
   better candidates and let it decide.
4. **Cross-encoder rerank.** Reads query and passage together instead of comparing two independent
   vectors, which is why it is far more accurate and far too slow to run over a whole corpus. It
   runs on the fused candidates only.
"""

from __future__ import annotations

import asyncio
import logging
import pathlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from firebreak import config

from . import embed, graph, store

log = logging.getLogger(__name__)

# RRF's damping constant. 60 is the value from the original paper and the usual default; it is
# large enough that rank 1 and rank 2 are not wildly far apart, which stops a single arm's top hit
# from dominating a fusion the other arm disagrees with.
RRF_K = 60

# A document about a neighbouring service is worth surfacing but is not what was asked about.
NEIGHBOUR_WEIGHT = 0.55
# Postmortems decay with age: a half-life, not a cliff, so a slightly older one still competes.
POSTMORTEM_HALF_LIFE_DAYS = 90.0


@dataclass
class Hit:
    """One retrieved passage and the story of how it got here."""

    id: str
    source: str
    doc_type: str
    service: str
    title: str
    section: str
    body: str
    doc_date: datetime | None = None
    score: float = 0.0
    # Which arms found it, and where each put it. Kept because it is the only way to see, after
    # the fact, whether the dense arm is earning its place.
    ranks: dict[str, int] = field(default_factory=dict)
    rerank_score: float | None = None
    weighted: bool = False

    @property
    def citation(self) -> str:
        return f"{self.source}#{self.section}" if self.section else self.source

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source": self.source,
            "docType": self.doc_type,
            "service": self.service,
            "title": self.title,
            "section": self.section,
            "body": self.body,
            "citation": self.citation,
            "score": round(self.score, 5),
            "ranks": self.ranks,
            "rerankScore": None if self.rerank_score is None else round(self.rerank_score, 3),
        }


def _hit(row: dict[str, Any]) -> Hit:
    return Hit(
        id=row["id"],
        source=row["source"],
        doc_type=row["doc_type"],
        service=row["service"],
        title=row["title"],
        section=row["section"],
        body=row["body"],
        doc_date=row.get("doc_date"),
    )


def fuse(arms: dict[str, list[dict[str, Any]]]) -> list[Hit]:
    """Reciprocal Rank Fusion over named result lists.

    Each arm contributes `1 / (RRF_K + rank)` for every document it returned, so a document found
    by both arms beats one found brilliantly by a single arm -- which is the property the whole
    hybrid design is buying.
    """
    hits: dict[str, Hit] = {}
    for arm, rows in arms.items():
        for rank, row in enumerate(rows, start=1):
            hit = hits.get(row["id"])
            if hit is None:
                hit = hits[row["id"]] = _hit(row)
            hit.ranks[arm] = rank
            hit.score += 1.0 / (RRF_K + rank)
    return sorted(hits.values(), key=lambda h: h.score, reverse=True)


def _recency_factor(doc_date: datetime | None, now: datetime) -> float:
    if doc_date is None:
        return 1.0
    age_days = max(0.0, (now - doc_date).total_seconds() / 86_400)
    return 0.5 ** (age_days / POSTMORTEM_HALF_LIFE_DAYS)


def apply_context(
    hits: list[Hit],
    *,
    focus_service: str | None,
    neighbour_services: list[str],
    now: datetime | None = None,
) -> list[Hit]:
    """Weight by how related a document is, and how fresh.

    Only postmortems get the recency treatment. A runbook does not become less true with age, and
    decaying it would quietly bury the stable advice under whatever was written most recently.
    """
    now = now or datetime.now(UTC)
    neighbours = set(neighbour_services or [])
    for hit in hits:
        factor = 1.0
        if focus_service and hit.service in neighbours and hit.service != focus_service:
            factor *= NEIGHBOUR_WEIGHT
            hit.weighted = True
        if hit.doc_type == "postmortem":
            factor *= _recency_factor(hit.doc_date, now)
            hit.weighted = True
        hit.score *= factor
    return sorted(hits, key=lambda h: h.score, reverse=True)


async def search(
    query: str,
    *,
    focus_service: str | None = None,
    top_k: int | None = None,
    candidates: int | None = None,
    expand: bool = True,
    corpus_root: pathlib.Path | str = "/app/knowledge",
    use_rerank: bool = True,
) -> list[Hit]:
    """The whole pipeline. Returns at most `top_k` hits, best first."""
    top_k = top_k or config.RETRIEVAL_TOP_K
    candidates = candidates or config.RETRIEVAL_CANDIDATES
    if not query.strip():
        return []

    neighbour_services = (
        graph.neighbours(focus_service, corpus_root) if (expand and focus_service) else []
    )

    # The two arms run together. The dense arm has to embed the query first, so it is the slower
    # of the two by a wide margin, and sequencing them would add its latency to the lexical arm's
    # for no reason.
    async def _dense() -> list[dict[str, Any]]:
        try:
            vector = await embed.embed_query(query)
            return await store.dense(vector, candidates)
        except Exception as exc:  # noqa: BLE001
            # Lexical-only is a worse answer, not no answer.
            log.warning("dense retrieval unavailable", extra={"error": str(exc)})
            return []

    async def _lexical() -> list[dict[str, Any]]:
        try:
            return await store.lexical(query, candidates)
        except Exception as exc:  # noqa: BLE001
            log.warning("lexical retrieval failed", extra={"error": str(exc)})
            return []

    lexical_rows, dense_rows = await asyncio.gather(_lexical(), _dense())
    if not lexical_rows and not dense_rows:
        return []

    hits = fuse({"lexical": lexical_rows, "dense": dense_rows})
    hits = apply_context(hits, focus_service=focus_service, neighbour_services=neighbour_services)
    hits = hits[:candidates]

    if use_rerank and len(hits) > 1:
        try:
            scores = await embed.rerank(query, [f"{h.title} {h.section}\n{h.body}" for h in hits])
            for hit, score in zip(hits, scores, strict=True):
                hit.rerank_score = score
            # Sorted on the reranker alone. Mixing it with the fusion score would need the two to
            # be on comparable scales, and the reranker's are unbounded logits -- the exact problem
            # RRF was chosen to avoid, reintroduced at the last step.
            hits.sort(key=lambda h: (h.rerank_score is None, -(h.rerank_score or 0.0)))
        except Exception as exc:  # noqa: BLE001
            log.warning("rerank unavailable; keeping fused order", extra={"error": str(exc)})

    return hits[:top_k]


def as_digest(hits: list[Hit], *, snippet: int = 160) -> str:
    """A compact listing, for deciding whether a search worked.

    The judge only has to tell whether the results are about the right thing, and a citation, a
    heading and the first line or two settle that. Sending it the full passages costs four to five
    times the tokens for a decision that does not improve -- which matters against a ceiling of
    8,000 tokens a minute shared with three other specialists.
    """
    if not hits:
        return "Nothing was returned."
    return "\n".join(
        f"{i}. [{h.citation}] {h.title} > {h.section}\n   {h.body[:snippet].strip()}..."
        for i, h in enumerate(hits, start=1)
    )


def as_context(hits: list[Hit], *, char_budget: int = 3_000) -> str:
    """Render hits for a prompt, with citations and a hard budget.

    Every passage is labelled with the citation an agent must use, so a claim in a report can be
    traced to the document it came from -- the same discipline the tool-output fence enforces for
    metrics and logs.
    """
    if not hits:
        return "No runbook or catalog entry matched."
    out: list[str] = []
    used = 0
    for hit in hits:
        block = f"[{hit.citation}] {hit.title} > {hit.section}\n{hit.body}"
        if used + len(block) > char_budget:
            break
        out.append(block)
        used += len(block)
    return "\n\n---\n\n".join(out)
