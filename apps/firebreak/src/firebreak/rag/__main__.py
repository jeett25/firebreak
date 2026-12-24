"""A small CLI for the corpus, so the Makefile does not have to inline Python.

python -m firebreak.rag ingest
python -m firebreak.rag search "checkout is failing" checkout
python -m firebreak.rag stats
"""

from __future__ import annotations

import asyncio
import json
import sys

from firebreak import config
from firebreak.db.pool import close_pool, open_pool

from . import ingest as ingest_mod
from . import retrieve, store


async def _ingest() -> int:
    print(json.dumps(await ingest_mod.ingest(config.KNOWLEDGE_ROOT), indent=2))
    return 0


async def _stats() -> int:
    print(json.dumps(await store.stats(), indent=2))
    return 0


async def _search(query: str, service: str = "") -> int:
    hits = await retrieve.search(
        query, focus_service=service or None, corpus_root=config.KNOWLEDGE_ROOT
    )
    if not hits:
        print("no matches")
        return 0
    for i, hit in enumerate(hits, start=1):
        rr = "   n/a" if hit.rerank_score is None else f"{hit.rerank_score:6.2f}"
        print(f"{i}. [{rr}] {hit.citation}")
        print(f"      arms={hit.ranks}  service={hit.service}")
        print(f"      {hit.body[:160].replace(chr(10), ' ')}...")
    return 0


async def _main() -> int:
    args = sys.argv[1:]
    command = args[0] if args else "stats"
    await open_pool()
    try:
        if command == "ingest":
            return await _ingest()
        if command == "stats":
            return await _stats()
        if command == "search":
            if len(args) < 2:
                print('usage: python -m firebreak.rag search "<query>" [service]', file=sys.stderr)
                return 2
            return await _search(args[1], args[2] if len(args) > 2 else "")
        print(f"unknown command: {command}", file=sys.stderr)
        return 2
    finally:
        await close_pool()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
