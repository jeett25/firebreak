"""Postgres access for the change log, split so that read-only is structural.

This server is the one that writes: nothing in the system records when a flag changed, so the
watcher has to create the history the tools serve. That makes "agents never get write access"
more delicate here than on the other tool servers, so the split is made two ways at once and
both are checkable by reading this file:

1. **Two statement tables, two classes.** `_SELECTS` and `_WRITES` are the complete set of SQL
   this process will ever send. `ChangeLogReader` can only reach `_SELECTS`; `ChangeLogWriter`
   can only reach `_WRITES`. The MCP tools are handed a `ChangeLogReader` and nothing else, so
   there is no code path from a tool to an INSERT. No tool takes raw SQL -- the only thing a tool
   supplies is bound parameters.
2. **The database enforces it too.** Every reader connection is opened `read_only`, which makes
   Postgres itself reject a write on that session. A bug that somehow put an INSERT into
   `_SELECTS` would still fail, with `cannot execute INSERT in a read-only transaction`.

Connections are opened per call rather than pooled. Tool calls arrive a few per agent step and
the watcher only connects when a flag actually moved, so the cost is one connect per query
against a container on the same network, in exchange for no pool to go stale across a Postgres
restart -- which, for a service whose whole job is to still be recording when things break, is
the better trade.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from time import monotonic
from typing import Any

import psycopg
from psycopg import AsyncCursor
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .config import (
    CHANGE_LOG_TABLE,
    DATABASE_URL,
    DB_TIMEOUT_SECONDS,
    FLAGD_SOURCE,
    HEALTH_PROBE_CACHE_SECONDS,
    HEALTH_PROBE_TIMEOUT_SECONDS,
)

# --------------------------------------------------------------------------------------------
# The read surface. Every statement here is a SELECT. Filters are NULL-tolerant so that one
# statement serves every combination of filters a tool can ask for, rather than SQL being built
# from arguments.
# --------------------------------------------------------------------------------------------
_CHANGE_FILTERS = """
    WHERE occurred_at >= %(after)s
      AND occurred_at <= %(before)s
      AND (%(source)s::text IS NULL OR source = %(source)s)
      AND (%(kind)s::text IS NULL OR kind = %(kind)s)
      AND (%(target)s::text IS NULL OR target = %(target)s)
      AND (%(exclude_kind)s::text IS NULL OR kind <> %(exclude_kind)s)
"""

_SELECTS: dict[str, str] = {
    # The window query behind both `recent_changes` and `flag_history`.
    "changes_window": f"""
        SELECT id, occurred_at, source, kind, target, previous_value, new_value, detail
          FROM {CHANGE_LOG_TABLE}
        {_CHANGE_FILTERS}
         ORDER BY occurred_at DESC, id DESC
         LIMIT %(limit)s
    """,
    # The same filters without the cap, so a result can say how many rows it did not show.
    "changes_window_count": f"""
        SELECT count(*) AS total
          FROM {CHANGE_LOG_TABLE}
        {_CHANGE_FILTERS}
    """,
    # The most recent recorded value of every flag: what `flag_state` joins onto the live file,
    # and what the watcher reads at startup so a restart does not re-record a baseline.
    "flag_last_change": f"""
        SELECT DISTINCT ON (target)
               target, occurred_at, kind, previous_value, new_value
          FROM {CHANGE_LOG_TABLE}
         WHERE source = %(source)s
         ORDER BY target, occurred_at DESC, id DESC
    """,
    "row_count": f"SELECT count(*) AS total FROM {CHANGE_LOG_TABLE}",
    "ping": "SELECT 1 AS ok",
}

# --------------------------------------------------------------------------------------------
# The write surface. Reachable only from ChangeLogWriter, which only the watcher holds.
# --------------------------------------------------------------------------------------------
_WRITES: dict[str, str] = {
    "create_table": f"""
        CREATE TABLE IF NOT EXISTS {CHANGE_LOG_TABLE} (
            id              BIGSERIAL PRIMARY KEY,
            occurred_at     TIMESTAMPTZ NOT NULL,
            recorded_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
            source          TEXT NOT NULL,
            kind            TEXT NOT NULL,
            target          TEXT NOT NULL,
            previous_value  TEXT,
            new_value       TEXT,
            detail          JSONB NOT NULL DEFAULT '{{}}'::jsonb
        )
    """,
    # "What changed in the 30 minutes before the incident started" is always a window scan.
    "create_occurred_index": f"""
        CREATE INDEX IF NOT EXISTS {CHANGE_LOG_TABLE}_occurred_at_idx
            ON {CHANGE_LOG_TABLE} (occurred_at DESC)
    """,
    # "What has this flag done lately" is always one target over a window.
    "create_target_index": f"""
        CREATE INDEX IF NOT EXISTS {CHANGE_LOG_TABLE}_target_idx
            ON {CHANGE_LOG_TABLE} (source, target, occurred_at DESC)
    """,
    "insert_change": f"""
        INSERT INTO {CHANGE_LOG_TABLE}
               (occurred_at, source, kind, target, previous_value, new_value, detail)
        VALUES (%(occurred_at)s, %(source)s, %(kind)s, %(target)s,
                %(previous_value)s, %(new_value)s, %(detail)s)
     RETURNING id, occurred_at
    """,
}


class ChangeLogUnavailable(RuntimeError):
    """Postgres could not be reached, or refused the statement. Safe to show the agent."""


def _ts(value: float) -> datetime:
    """Unix seconds to an aware UTC datetime, which is what TIMESTAMPTZ wants."""
    return datetime.fromtimestamp(value, UTC)


class ChangeLogReader:
    """SELECT-only access to the change log. This is what the tools are given."""

    def __init__(self, dsn: str = DATABASE_URL, timeout: float = DB_TIMEOUT_SECONDS):
        self.dsn = dsn
        self.timeout = timeout
        self._probe: tuple[float, bool] | None = None  # (monotonic time, answer)

    @asynccontextmanager
    async def _session(
        self, connect_seconds: float | None = None
    ) -> AsyncIterator[AsyncCursor[dict[str, Any]]]:
        """One read-only connection, so a tool that needs two statements pays one connect.

        A connect to the neighbouring container measures about 150ms, and `recent_changes` needs
        its rows and its total, so doing both on one session is the difference between 0.15s and
        0.3s of pure overhead on every agent step.
        """
        try:
            async with await psycopg.AsyncConnection.connect(
                self.dsn, connect_timeout=connect_seconds or self.timeout, row_factory=dict_row
            ) as conn:
                # Postgres refuses writes on this session, whatever the statement turns out to be.
                await conn.set_read_only(True)
                async with conn.cursor() as cur:
                    yield cur
        except psycopg.Error as exc:
            raise ChangeLogUnavailable(
                f"could not read the change log: {type(exc).__name__}: "
                f"{str(exc).strip() or 'no detail'}"
            ) from exc

    @staticmethod
    async def _fetch(
        cur: AsyncCursor[dict[str, Any]], key: str, params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        statement = _SELECTS[key]  # KeyError here is a bug in our code, not an agent's argument.
        await cur.execute(statement, params or {})
        return await cur.fetchall()

    async def changes(
        self,
        *,
        after: float,
        before: float,
        source: str | None,
        kind: str | None,
        target: str | None,
        exclude_kind: str | None,
        limit: int,
    ) -> tuple[list[dict[str, Any]], int]:
        """Rows in the window, newest first, plus how many there were before the cap."""
        params = {
            "after": _ts(after),
            "before": _ts(before),
            "source": source,
            "kind": kind,
            "target": target,
            "exclude_kind": exclude_kind,
        }
        async with self._session() as cur:
            rows = await self._fetch(cur, "changes_window", {**params, "limit": limit})
            counted = await self._fetch(cur, "changes_window_count", params)
        return rows, int(counted[0]["total"]) if counted else 0

    async def flag_last_change(self) -> dict[str, dict[str, Any]]:
        """Keyed by flag name: the most recent row the watcher wrote for each flag."""
        async with self._session() as cur:
            rows = await self._fetch(cur, "flag_last_change", {"source": FLAGD_SOURCE})
        return {row["target"]: row for row in rows}

    async def row_count(self) -> int:
        async with self._session() as cur:
            rows = await self._fetch(cur, "row_count")
        return int(rows[0]["total"]) if rows else 0

    async def reachable(self, budget: float = HEALTH_PROBE_TIMEOUT_SECONDS) -> bool:
        """Used by /health to report Postgres as information, without failing liveness.

        Hard-capped by `budget`, and cached for `HEALTH_PROBE_CACHE_SECONDS`: compose's
        healthcheck gives the whole request 3 seconds and runs it every 3 seconds while starting,
        so a slow Postgres must come back as `database_reachable: false` rather than as a dead
        container, and must not cost a fresh connection on every check. `connect_timeout` only
        bounds the connect, so `asyncio.timeout` bounds the whole probe as well.
        """
        now = monotonic()
        if self._probe is not None and now - self._probe[0] < HEALTH_PROBE_CACHE_SECONDS:
            return self._probe[1]
        answer = True
        try:
            async with asyncio.timeout(budget):
                async with self._session(connect_seconds=budget) as cur:
                    await self._fetch(cur, "ping")
        except (ChangeLogUnavailable, TimeoutError):
            answer = False
        self._probe = (now, answer)
        return answer


class ChangeLogWriter:
    """The only INSERT path in this process. Held by the watcher, never by a tool."""

    def __init__(self, dsn: str = DATABASE_URL, timeout: float = DB_TIMEOUT_SECONDS):
        self.dsn = dsn
        self.timeout = timeout
        self._probe: tuple[float, bool] | None = None  # (monotonic time, answer)

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncCursor[dict[str, Any]]]:
        """One writable connection, one transaction: the rows from a single file edit land
        together or not at all, and 22 baseline rows cost one connect rather than 22."""
        try:
            async with await psycopg.AsyncConnection.connect(
                self.dsn, connect_timeout=self.timeout, row_factory=dict_row
            ) as conn:
                async with conn.cursor() as cur:
                    yield cur
        except psycopg.Error as exc:
            raise ChangeLogUnavailable(
                f"could not write to the change log: {type(exc).__name__}: "
                f"{str(exc).strip() or 'no detail'}"
            ) from exc

    async def ensure_schema(self) -> None:
        """Idempotent: safe on every start, and on a database Session 6 has already migrated."""
        async with self._session() as cur:
            for key in ("create_table", "create_occurred_index", "create_target_index"):
                await cur.execute(_WRITES[key])

    async def record_many(self, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Append rows for one observed edit. Returns the ids and stored timestamps."""
        if not entries:
            return []
        written: list[dict[str, Any]] = []
        async with self._session() as cur:
            for entry in entries:
                await cur.execute(
                    _WRITES["insert_change"],
                    {
                        "occurred_at": _ts(entry["occurred_at"]),
                        "source": entry["source"],
                        "kind": entry["kind"],
                        "target": entry["target"],
                        "previous_value": entry["previous_value"],
                        "new_value": entry["new_value"],
                        "detail": Jsonb(entry["detail"]),
                    },
                )
                row = await cur.fetchone()
                if row is not None:
                    written.append(row)
        return written
