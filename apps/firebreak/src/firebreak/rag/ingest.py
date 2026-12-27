"""Reading knowledge/ into the chunks table.

Idempotent by content hash, so running it on every start is cheap and running it twice is a no-op.
That matters more than it sounds: the alternative is a human remembering to re-ingest after editing
a runbook, and the failure mode of forgetting is an agent confidently citing deleted advice.
"""

from __future__ import annotations

import logging
import pathlib
from typing import Any

from . import embed, learn, store
from .chunk import Chunk, chunk_catalog, chunk_markdown

log = logging.getLogger(__name__)

CATALOG_NAME = "service-catalog.yaml"


def collect(root: pathlib.Path) -> list[Chunk]:
    """Chunk every document under `root`. No I/O beyond reading files."""
    chunks: list[Chunk] = []

    catalog = root / CATALOG_NAME
    if catalog.is_file():
        chunks += chunk_catalog(catalog.read_text(), CATALOG_NAME)

    for path in sorted(root.rglob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        rel = path.relative_to(root).as_posix()
        chunks += chunk_markdown(path.read_text(), rel)

    return chunks


async def ingest(root: pathlib.Path | str, *, embed_new: bool = True) -> dict[str, Any]:
    """Chunk the corpus, embed what changed, and write it.

    Only changed chunks are embedded: the hash comparison happens in `store.upsert`, but embedding
    before that comparison would mean paying for every chunk on every run. So the comparison is
    done twice -- once here to decide what to embed, once in the upsert to decide what to write.
    The duplication buys a re-ingest that costs milliseconds instead of a minute.
    """
    root = pathlib.Path(root)
    if not root.is_dir():
        return {"error": f"no corpus at {root}", "chunks": 0}

    chunks = collect(root)
    if not chunks:
        return {"chunks": 0, "written": 0, "skipped": 0, "embedded": 0}

    # A chunk needs embedding if its text changed *or* if it has no vector. The second case is not
    # hypothetical: when the model is unavailable the upsert below writes rows with a NULL
    # embedding on purpose, so that lexical search still works. Comparing hashes alone would call
    # those rows current forever and the corpus would never recover its vectors.
    existing = await _hashes([c.source for c in chunks])
    changed = [c for c in chunks if existing.get((c.source, c.section)) != c.content_hash]

    vectors: list[list[float] | None] = [None] * len(chunks)
    embedded = 0
    if embed_new and changed:
        try:
            new_vectors = await embed.embed_documents([c.embed_text for c in changed])
            by_key = {(c.source, c.section): v for c, v in zip(changed, new_vectors, strict=True)}
            vectors = [by_key.get((c.source, c.section)) for c in chunks]
            embedded = len(new_vectors)
        except Exception as exc:  # noqa: BLE001
            # Write the rows anyway. Lexical search works without a vector, so a corpus that is
            # findable by keyword beats a corpus that is not there at all.
            log.warning(
                "embedding failed; writing chunks without vectors", extra={"error": str(exc)}
            )

    result = await store.upsert(chunks, vectors)

    # Drop anything the corpus no longer contains -- but only among the documents that come
    # from files. Postmortems are written into the same table by `learn.py` from Sevline, so
    # a file ingest that pruned "anything not in this directory" would delete every postmortem
    # the system has learned, on every restart, silently.
    sources = sorted({c.source for c in chunks})
    removed = await store.drop_missing(sources, keep_prefixes=(learn.SOURCE_PREFIX,))
    for source in sources:
        removed += await store.prune_sections(
            source, sorted({c.section for c in chunks if c.source == source})
        )

    out = {
        "chunks": len(chunks),
        "embedded": embedded,
        "removed": removed,
        **result,
    }
    log.info("corpus ingested", extra=out)
    return out


async def _hashes(sources: list[str]) -> dict[tuple[str, str], str]:
    from firebreak.db.pool import pool

    async with pool().connection() as conn:
        rows = await (
            await conn.execute(
                "SELECT source, section, content_hash, embedding IS NOT NULL AS has_embedding "
                "FROM knowledge_chunks WHERE source = ANY(%s)",
                (sorted(set(sources)),),
            )
        ).fetchall()
    # A row with no vector reports no hash, so the caller treats it as changed.
    return {(r["source"], r["section"]): r["content_hash"] for r in rows if r["has_embedding"]}
