"""The one Postgres pool in this process.

`AsyncConnectionPool` is created lazily and handed to both the repositories here and the
LangGraph checkpointer, which accepts a pool in place of a connection. `open=False` at
construction is deliberate: psycopg warns if a pool opens in a constructor, because the
event loop may not be running yet, and `uvicorn --reload` imports this module before it is.
"""

from __future__ import annotations

import asyncio
import logging

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from firebreak import config

logger = logging.getLogger(__name__)

_pool: AsyncConnectionPool | None = None


def dsn() -> str:
    if not config.DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set")
    return config.DATABASE_URL


async def open_pool() -> AsyncConnectionPool:
    """Open the pool, or return the one already open."""
    global _pool
    if _pool is not None:
        return _pool
    pool = AsyncConnectionPool(
        dsn(),
        min_size=1,
        # Small on purpose: the checkpointer, the repositories, the SSE replay queries and
        # the outbox worker all draw on this, but each holds a connection for milliseconds.
        max_size=8,
        open=False,
        # Every checkpointer statement and every query here expects autocommit; explicit
        # transactions are opened with `async with conn.transaction()` where they are wanted.
        kwargs={"autocommit": True, "row_factory": dict_row},
    )
    await pool.open(wait=True, timeout=30)
    _pool = pool
    logger.info("postgres pool open", extra={"fields": {"max_size": 8}})
    return pool


def pool() -> AsyncConnectionPool:
    if _pool is None:
        raise RuntimeError("the Postgres pool is not open: call open_pool() during startup")
    return _pool


def pool_if_open() -> AsyncConnectionPool | None:
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def reachable(budget: float = 2.0) -> bool:
    """For `/health`. Own short leash, so a slow database cannot hold the probe past the
    healthcheck's own budget and get the container restarted while it is serving fine."""
    if _pool is None:
        return False
    try:
        async with asyncio.timeout(budget), _pool.connection() as conn:
            await conn.execute("SELECT 1")
        return True
    except Exception:
        return False
