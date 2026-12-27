"""The SQL half of retrieval: writing chunks, and the two searches that feed fusion.

Kept apart from `db/repo.py` because it is the only module that needs pgvector registered on a
connection, and because the two searches read far more naturally beside each other than they would
scattered among the run and outbox statements.
"""

from __future__ import annotations

import logging
from typing import Any

from pgvector.psycopg import register_vector_async
from psycopg import AsyncConnection

from firebreak.db.pool import pool

from .chunk import Chunk

log = logging.getLogger(__name__)

# Chunk columns worth returning to a caller. `embedding` is deliberately absent: 384 floats per row
# is a lot of bytes to move for something nothing downstream reads.
_COLS = "id, source, doc_type, service, title, section, body, doc_date, token_estimate"


async def _prepare(conn: AsyncConnection) -> None:
    """Teach this connection the `vector` type.

    Needed once per connection, and the pool hands out connections it has used before, so this is
    cheap but not free to skip: without it psycopg sends a vector as an unknown type and Postgres
    refuses the parameter.
    """
    await register_vector_async(conn)


async def upsert(chunks: list[Chunk], vectors: list[list[float] | None]) -> dict[str, int]:
    """Write chunks, skipping any whose content has not changed.

    The skip is what makes re-ingest cheap: an unchanged runbook costs one comparison per chunk
    instead of an embedding. `ON CONFLICT (source, section)` rather than on `id` because the id is
    derived from exactly those two, so they are the same key spelled twice, and the pair is the one
    a human would recognise in a conflict message.
    """
    written = skipped = 0
    async with pool().connection() as conn:
        await _prepare(conn)
        for chunk, vector in zip(chunks, vectors, strict=True):
            row = await (
                await conn.execute(
                    "SELECT content_hash, embedding IS NOT NULL AS has_embedding "
                    "FROM knowledge_chunks WHERE source = %s AND section = %s",
                    (chunk.source, chunk.section),
                )
            ).fetchone()
            # Unchanged text is only a reason to skip if the row is actually complete. A row
            # written while the model was down has the right hash and no vector, and skipping it
            # on the hash alone would throw away the vector we have just computed for it.
            unchanged = row and row["content_hash"] == chunk.content_hash
            complete = bool(row and row["has_embedding"]) or vector is None
            if unchanged and complete:
                skipped += 1
                continue
            await conn.execute(
                """
                INSERT INTO knowledge_chunks
                    (id, source, doc_type, service, title, section, body, content_hash,
                     doc_date, embedding, token_estimate, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
                ON CONFLICT (source, section) DO UPDATE SET
                    doc_type = EXCLUDED.doc_type,
                    service = EXCLUDED.service,
                    title = EXCLUDED.title,
                    body = EXCLUDED.body,
                    content_hash = EXCLUDED.content_hash,
                    doc_date = EXCLUDED.doc_date,
                    embedding = EXCLUDED.embedding,
                    token_estimate = EXCLUDED.token_estimate,
                    updated_at = now()
                """,
                (
                    chunk.id,
                    chunk.source,
                    chunk.doc_type,
                    chunk.service,
                    chunk.title,
                    chunk.section,
                    chunk.body,
                    chunk.content_hash,
                    chunk.doc_date,
                    vector,
                    chunk.token_estimate,
                ),
            )
            written += 1
    return {"written": written, "skipped": skipped}


async def drop_missing(sources: list[str], *, keep_prefixes: tuple[str, ...] = ()) -> int:
    """Delete chunks whose source file is gone, and sections a file no longer has.

    Without this a renamed heading leaves its old chunk behind forever, and it stays retrievable,
    which is worse than it sounds: stale advice that still ranks is advice an agent will cite.

    `keep_prefixes` is what keeps the file ingest from deleting documents it never wrote. The
    table holds two kinds of row: files under `knowledge/`, and postmortems synced from Sevline
    under `postmortems/`. Each is authoritative over its own namespace and must not prune the
    other's.
    """
    if not sources:
        return 0
    conditions = ["source <> ALL(%s)"]
    params: list[Any] = [sources]
    for prefix in keep_prefixes:
        conditions.append("source NOT LIKE %s")
        params.append(f"{prefix}%")
    async with pool().connection() as conn:
        cur = await conn.execute(
            f"DELETE FROM knowledge_chunks WHERE {' AND '.join(conditions)} RETURNING id",
            tuple(params),
        )
        return len(await cur.fetchall())


async def prune_sections(source: str, keep: list[str]) -> int:
    async with pool().connection() as conn:
        cur = await conn.execute(
            "DELETE FROM knowledge_chunks WHERE source = %s AND section <> ALL(%s) RETURNING id",
            (source, keep),
        )
        return len(await cur.fetchall())


async def lexical(
    query: str, limit: int, services: list[str] | None = None
) -> list[dict[str, Any]]:
    """Full-text search. Finds the exact token a vector blurs away.

    `websearch_to_tsquery` rather than `plainto_tsquery` so a quoted phrase in a query is honoured
    and a stray operator cannot raise: `plainto_tsquery` throws on some punctuation that an agent's
    reformulated query may well contain.

    `ts_rank_cd` weighs how close the matched terms are to each other, which suits documents whose
    sections are short and topically tight.
    """
    sql = f"""
        SELECT {_COLS},
               ts_rank_cd(
                   to_tsvector('english', title || ' ' || section || ' ' || body),
                   websearch_to_tsquery('english', %(q)s)
               ) AS score
        FROM knowledge_chunks
        WHERE to_tsvector('english', title || ' ' || section || ' ' || body)
              @@ websearch_to_tsquery('english', %(q)s)
          {{service_filter}}
        ORDER BY score DESC
        LIMIT %(limit)s
    """
    params: dict[str, Any] = {"q": query, "limit": limit}
    if services:
        sql = sql.replace("{service_filter}", "AND service = ANY(%(services)s)")
        params["services"] = services
    else:
        sql = sql.replace("{service_filter}", "")
    async with pool().connection() as conn:
        return await (await conn.execute(sql, params)).fetchall()


async def dense(
    vector: list[float], limit: int, services: list[str] | None = None
) -> list[dict[str, Any]]:
    """Vector search. Finds the paraphrase that shares no words with the document.

    `<=>` is cosine distance, so smaller is nearer; it is turned into a similarity here only so
    that every arm of the search reports "higher is better" and nothing downstream has to remember
    which way round this one is.
    """
    # `::vector` is not decoration. psycopg adapts a Python list to double precision[], and while
    # Postgres will coerce that on assignment into a vector column -- which is why the insert in
    # `upsert` works -- the `<=>` operator has no such coercion and fails with "operator does not
    # exist: vector <=> double precision[]". pgvector registers the cast, so naming it is enough,
    # and it keeps this module from having to care whether the caller brought a list or an array.
    sql = f"""
        SELECT {_COLS}, 1 - (embedding <=> %(v)s::vector) AS score
        FROM knowledge_chunks
        WHERE embedding IS NOT NULL
          {{service_filter}}
        ORDER BY embedding <=> %(v)s::vector
        LIMIT %(limit)s
    """
    params: dict[str, Any] = {"v": vector, "limit": limit}
    if services:
        sql = sql.replace("{service_filter}", "AND service = ANY(%(services)s)")
        params["services"] = services
    else:
        sql = sql.replace("{service_filter}", "")
    async with pool().connection() as conn:
        await _prepare(conn)
        return await (await conn.execute(sql, params)).fetchall()


async def stats() -> dict[str, Any]:
    """What is in the corpus. Reported by /health so an empty corpus is visible."""
    async with pool().connection() as conn:
        row = await (
            await conn.execute(
                """
                SELECT count(*) AS chunks,
                       count(embedding) AS embedded,
                       count(DISTINCT source) AS sources
                FROM knowledge_chunks
                """
            )
        ).fetchone()
    return dict(row or {"chunks": 0, "embedded": 0, "sources": 0})
