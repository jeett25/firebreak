"""Score retrieval against the labelled query set: recall@5 and MRR.

Run inside the firebreak container, which has the models and the database:

    make rag-eval

It scores four configurations rather than one, because the interesting question is not "is
retrieval good" but "is each stage earning its place":

    lexical  - full-text search alone
    dense    - vector search alone
    hybrid   - the two fused with RRF
    full     - hybrid plus the cross-encoder rerank

If `full` does not beat `hybrid`, the reranker is costing latency for nothing. If `hybrid` does not
beat the better of its two arms, the fusion is not pulling its weight. Both are worth knowing, and
neither is visible from a single aggregate score.

**Recall@5** here means: did at least one relevant document appear in the top 5. With two to three
relevant documents per query and k=5, proportional recall would mostly measure how many labels a
query happens to have. **MRR** is the reciprocal rank of the first relevant document, which is what
matters when the result is going into a prompt -- what is at the top is what gets read.
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import json
import pathlib
import sys
from typing import Any

import yaml

sys.path.insert(0, "/app/src")

from firebreak.db.pool import close_pool, open_pool  # noqa: E402
from firebreak.rag import embed, retrieve, store  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
CORPUS = pathlib.Path("/app/knowledge")
K = 5

CONFIGS = {
    "lexical": {"arms": ("lexical",), "rerank": False},
    "dense": {"arms": ("dense",), "rerank": False},
    "hybrid": {"arms": ("lexical", "dense"), "rerank": False},
    # The control for the question the first results raise: if fusion is not helping, is the
    # lexical arm earning its latency at all, or is dense + rerank the whole story?
    "dense+rr": {"arms": ("dense",), "rerank": True},
    "full": {"arms": ("lexical", "dense"), "rerank": True},
}


async def _run_one(query: dict[str, Any], config_name: str) -> list[str]:
    """Return the ranked list of source files for one query under one configuration."""
    cfg = CONFIGS[config_name]
    q = query["q"]
    focus = query.get("service")
    candidates = 20

    arms: dict[str, list[dict[str, Any]]] = {}
    if "lexical" in cfg["arms"]:
        arms["lexical"] = await store.lexical(q, candidates)
    if "dense" in cfg["arms"]:
        vector = await embed.embed_query(q)
        arms["dense"] = await store.dense(vector, candidates)

    hits = retrieve.fuse(arms)
    neighbours = retrieve.graph.neighbours(focus, CORPUS) if focus else []
    hits = retrieve.apply_context(hits, focus_service=focus, neighbour_services=neighbours)
    hits = hits[:candidates]

    if cfg["rerank"] and len(hits) > 1:
        scores = await embed.rerank(q, [f"{h.title} {h.section}\n{h.body}" for h in hits])
        for hit, score in zip(hits, scores, strict=True):
            hit.rerank_score = score
        hits.sort(key=lambda h: -(h.rerank_score or 0.0))

    # Collapse to documents, keeping first appearance: the labels are per document, and a runbook
    # whose three chunks all rank highly should not count as three separate successes.
    seen: list[str] = []
    for hit in hits:
        if hit.source not in seen:
            seen.append(hit.source)
    return seen


def _score(ranked: list[str], relevant: list[str]) -> tuple[int, float]:
    """(hit@K, reciprocal rank) for one query."""
    want = set(relevant)
    rr = 0.0
    for i, source in enumerate(ranked, start=1):
        if source in want:
            rr = 1.0 / i
            break
    hit = int(any(s in want for s in ranked[:K]))
    return hit, rr


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="emit JSON instead of a table")
    ap.add_argument("--show-failures", action="store_true", help="list queries that missed")
    args = ap.parse_args()

    queries = (yaml.safe_load((HERE / "queries.yaml").read_text()) or {}).get("queries") or []
    if not queries:
        print("no queries", file=sys.stderr)
        return 1

    await open_pool()
    stats = await store.stats()
    if not stats.get("chunks"):
        print("corpus is empty -- run `make rag-ingest` first", file=sys.stderr)
        await close_pool()
        return 1

    results: dict[str, Any] = {"corpus": stats, "k": K, "configs": {}}
    failures: dict[str, list[str]] = collections.defaultdict(list)

    for name in CONFIGS:
        per_group: dict[str, list[tuple[int, float]]] = collections.defaultdict(list)
        for query in queries:
            ranked = await _run_one(query, name)
            hit, rr = _score(ranked, query["relevant"])
            per_group[query["group"]].append((hit, rr))
            if not hit and name == "full":
                failures[query["group"]].append(f"{query['q']}  (got: {', '.join(ranked[:3])})")

        overall = [p for pairs in per_group.values() for p in pairs]
        results["configs"][name] = {
            "recall_at_5": round(sum(h for h, _ in overall) / len(overall), 3),
            "mrr": round(sum(r for _, r in overall) / len(overall), 3),
            "n": len(overall),
            "by_group": {
                g: {
                    "recall_at_5": round(sum(h for h, _ in v) / len(v), 3),
                    "mrr": round(sum(r for _, r in v) / len(v), 3),
                    "n": len(v),
                }
                for g, v in sorted(per_group.items())
            },
        }

    await close_pool()

    if args.json:
        print(json.dumps(results, indent=2))
        return 0

    print(
        f"\ncorpus: {stats['chunks']} chunks, {stats['embedded']} embedded, "
        f"{stats['sources']} sources   |   {len(queries)} queries, k={K}\n"
    )
    groups = sorted({q["group"] for q in queries})
    cols = "  ".join(f"{g[:9]:>9s}" for g in groups)
    head = f"{'config':9s} {'recall@5':>9s} {'MRR':>6s}   " + cols
    print(head)
    print("-" * len(head))
    for name, data in results["configs"].items():
        row = f"{name:9s} {data['recall_at_5']:9.3f} {data['mrr']:6.3f}   "
        row += "  ".join(f"{data['by_group'][g]['mrr']:9.3f}" for g in groups)
        print(row)
    print(f"\n(per-group columns are MRR. groups: {', '.join(groups)})")

    if args.show_failures and failures:
        print("\nmissed entirely by `full`:")
        for group, items in sorted(failures.items()):
            for item in items:
                print(f"  [{group}] {item}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
