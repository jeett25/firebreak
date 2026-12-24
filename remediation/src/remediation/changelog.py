"""Remediation's own row in the change log.

This closes a gap recorded as an open issue in Session 7: when this service changed a flag,
`mcp-changes`'s file watcher noticed the edit about two seconds later and recorded it as an
anonymous `flagd` change. The Change specialist investigating the *next* incident would then
see "someone turned paymentFailure off at 14:07" with no idea it was us -- and an agent that
cannot tell its own footprints from a human's will eventually investigate itself.

So every effect writes a row here first, with `source = 'remediation'`, the action id and the
incident key in `detail`. The watcher still records its own `flagd` row for the same edit;
the two are not duplicates but two different facts -- what the file says, and who asked.

Writing is best-effort and deliberately so. The effect has already landed on the target by
the time this is called; failing the action because the audit row could not be written would
trade a recorded change for an unrecorded one, which is strictly worse. A failure is logged
and carried back on the result.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from . import config

logger = logging.getLogger(__name__)

# The only statement this module sends. No read surface at all: this service writes its own
# history and reads none -- reading the change log is the Change specialist's job, through
# mcp-changes, over a read-only connection.
_INSERT = f"""
    INSERT INTO {config.CHANGE_LOG_TABLE}
           (occurred_at, source, kind, target, previous_value, new_value, detail)
    VALUES (%(occurred_at)s, %(source)s, %(kind)s, %(target)s,
            %(previous_value)s, %(new_value)s, %(detail)s)
 RETURNING id
"""


class ChangeLogWriter:
    """One connection per write. Effects are rare -- a handful a day against a container on
    the same network -- so a pool would be state to keep healthy for no measurable gain."""

    def __init__(self, dsn: str = config.DATABASE_URL, timeout: float = config.DB_TIMEOUT_SECONDS):
        self.dsn = dsn
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.dsn)

    async def record(
        self,
        *,
        kind: str,
        target: str,
        previous_value: str | None,
        new_value: str | None,
        detail: dict[str, Any],
    ) -> int | None:
        """Returns the row id, or None if it could not be written. Never raises."""
        if not self.configured:
            logger.warning("no DATABASE_URL: this change will not be attributed to remediation")
            return None
        try:
            async with await psycopg.AsyncConnection.connect(
                self.dsn, connect_timeout=self.timeout
            ) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        _INSERT,
                        {
                            "occurred_at": datetime.now(UTC),
                            "source": config.CHANGE_SOURCE,
                            "kind": kind,
                            "target": target,
                            "previous_value": previous_value,
                            "new_value": new_value,
                            "detail": Jsonb(detail),
                        },
                    )
                    row = await cur.fetchone()
            return int(row[0]) if row else None
        except psycopg.Error as exc:
            # Logged, not raised. See the module docstring.
            logger.warning(
                "could not record the change",
                extra={"fields": {"target": target, "error": f"{type(exc).__name__}: {exc}"}},
            )
            return None

    async def reachable(self) -> bool:
        if not self.configured:
            return False
        try:
            async with await psycopg.AsyncConnection.connect(self.dsn, connect_timeout=2) as conn:
                await conn.execute("SELECT 1")
            return True
        except psycopg.Error:
            return False
