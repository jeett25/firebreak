"""The half of this server that creates the history the tools serve.

Nothing in the lab records when a flag changed. flagd reloads its file and forgets; `make flag`
rewrites the file and forgets. But "what changed just before the incident started" is the single
highest-value question in incident response, and in this lab a fault IS a flag change -- so if
nobody writes that down, the Change agent has nothing to answer with.

So: a background task, started from the MCP `lifespan`, polls the flag file and appends a row to
`change_log` whenever a flag's `defaultVariant` differs from the last value recorded for it.

Three decisions worth knowing about:

* **Poll, don't watch.** `make flag` rewrites the file IN PLACE, keeping the inode (it has to --
  flagd holds a watch on it). An inode-based watch would therefore see nothing. A stat() every two
  seconds, with a content hash to confirm, catches an in-place write for almost nothing, and needs
  no inotify or extra dependency inside the container.
* **The timestamp is the file's, not ours.** `occurred_at` is the file's mtime, so a change is
  recorded at the moment it was made rather than the moment we noticed, which matters when the
  agent is lining changes up against a metric that turned at 14:02:30.
* **State lives in Postgres, not in memory.** On start the watcher asks the change log for the
  last value of each flag. A flag it has never seen is recorded as a `flag_baseline` row, so
  `flag_state` works immediately; a flag whose file value differs from the last recorded value is
  recorded as a real `flag_change`, which is how a change made while this container was down is
  still caught -- late, but caught.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import UTC, datetime
from typing import Any

from .changelog import ChangeLogReader, ChangeLogUnavailable, ChangeLogWriter
from .config import (
    DB_PING_INTERVAL_SECONDS,
    DB_TIMEOUT_SECONDS,
    FLAGD_POLL_SECONDS,
    FLAGD_SOURCE,
    KIND_FLAG_BASELINE,
    KIND_FLAG_CHANGE,
)
from .flagfile import FlagFileInvalid, FlagFileReader, FlagFileSnapshot, FlagFileUnavailable
from .summarize import diff_flags

log = logging.getLogger("mcp_changes.watcher")


class FlagWatcher:
    """Polls the flag file and records what moved. The only holder of a ChangeLogWriter."""

    def __init__(
        self,
        flag_file: FlagFileReader,
        reader: ChangeLogReader,
        writer: ChangeLogWriter,
        *,
        poll_seconds: float = FLAGD_POLL_SECONDS,
    ):
        self._flag_file = flag_file
        self._reader = reader
        self._writer = writer
        self._poll_seconds = poll_seconds

        self._task: asyncio.Task[None] | None = None
        self._ready = False
        self._known: dict[str, str] = {}
        self._fingerprint: tuple[float, int, str] | None = None

        # Reported by /health, so a stuck watcher is visible without reading logs.
        self.started_at: float | None = None
        self.last_poll_at: float | None = None
        self.last_change_at: float | None = None
        self.changes_recorded = 0
        self.last_error: str | None = None
        # The database signal /health reports, refreshed here so the route never blocks on it.
        self.database_ok: bool | None = None
        self.database_checked_at: float | None = None

    # -- status ------------------------------------------------------------------------------

    def status(self) -> dict[str, Any]:
        return {
            "running": self._task is not None and not self._task.done(),
            "ready": self._ready,
            "poll_seconds": self._poll_seconds,
            "flags_tracked": len(self._known),
            "changes_recorded": self.changes_recorded,
            "last_poll_at": _iso_or_none(self.last_poll_at),
            "database_ok": self.database_ok,
            "database_checked_at": _iso_or_none(self.database_checked_at),
            "last_change_at": _iso_or_none(self.last_change_at),
            "last_error": self.last_error,
        }

    # -- lifecycle ---------------------------------------------------------------------------

    async def start(self) -> None:
        self.started_at = _now()
        self._task = asyncio.create_task(self._run(), name="flag-watcher")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
        self._task = None

    async def _run(self) -> None:
        """Never raises. A watcher that dies on the first unreachable Postgres is worse than one
        that keeps retrying, because the tools would stay up and quietly serve a frozen history."""
        while True:
            try:
                if not self._ready:
                    await self._bootstrap()
                    self._note_database(True)  # bootstrap read and wrote; Postgres answered.
                else:
                    await self._poll()
                    await self._ping_database_if_due()
                self.last_error = None
            except asyncio.CancelledError:
                raise
            except ChangeLogUnavailable as exc:
                self._note_database(False)
                self.last_error = str(exc)
                log.warning("watcher: %s", exc)
            except (FlagFileUnavailable, FlagFileInvalid) as exc:
                self.last_error = str(exc)
                log.warning("watcher: %s", exc)
            except Exception as exc:  # noqa: BLE001 - the loop must outlive any single tick
                self.last_error = f"{type(exc).__name__}: {exc}"
                log.exception("watcher: unexpected error")
            await asyncio.sleep(self._poll_seconds)

    def _note_database(self, ok: bool) -> None:
        self.database_ok = ok
        self.database_checked_at = _now()

    async def _ping_database_if_due(self) -> None:
        """A cheap SELECT 1 every DB_PING_INTERVAL_SECONDS, so that a Postgres that went away
        while no flag changed still shows up in /health rather than looking fine forever."""
        due = self.database_checked_at is None or (
            _now() - self.database_checked_at >= DB_PING_INTERVAL_SECONDS
        )
        if due:
            # The full timeout, not the short fallback budget: this is not on a request path.
            self._note_database(await self._reader.reachable(DB_TIMEOUT_SECONDS))

    # -- the work ----------------------------------------------------------------------------

    async def _bootstrap(self) -> None:
        """Create the table, then reconcile the file against whatever history already exists."""
        await self._writer.ensure_schema()
        recorded = await self._reader.flag_last_change()
        snapshot = self._flag_file.read()

        last_values = {key: row["new_value"] for key, row in recorded.items()}
        self._known = {key: value for key, value in last_values.items() if value is not None}

        await self._record_deltas(snapshot, first_run=True)
        self._fingerprint = _fingerprint(snapshot)
        self._ready = True
        self.last_poll_at = _now()
        log.info(
            "watcher ready: %d flags in %s, %d already in the change log",
            len(snapshot.flags),
            self._flag_file.path,
            len(recorded),
        )

    async def _poll(self) -> None:
        self.last_poll_at = _now()
        mtime, size = self._flag_file.stat()
        if self._fingerprint is not None and (mtime, size) == self._fingerprint[:2]:
            return  # The common case: the file has not been touched. One stat(), no read.

        snapshot = self._flag_file.read()
        fingerprint = _fingerprint(snapshot)
        if fingerprint == self._fingerprint:
            return  # mtime moved but the bytes did not: a rewrite with the same content.

        await self._record_deltas(snapshot, first_run=False)
        self._fingerprint = fingerprint

    async def _record_deltas(self, snapshot: FlagFileSnapshot, *, first_run: bool) -> None:
        """Write one row per flag that moved. The only call site of the writer's INSERT.

        All the rows from one observed edit go in one transaction, so a reader can never see half
        of a `make flag` that moved two flags -- and in-memory state is only advanced once the
        write has committed, so a failed write is retried on the next poll instead of being lost.
        """
        deltas = diff_flags(self._known, snapshot.variants)
        if not deltas:
            return

        entries: list[dict[str, Any]] = []
        for delta in deltas:
            baseline = first_run and delta.previous is None
            flag = snapshot.flags.get(delta.key, {})
            detail: dict[str, Any] = {
                "description": flag.get("description"),
                "flag_state": flag.get("state"),
                "new_variant_value": flag.get("variants", {}).get(delta.new),
                "detected_at": _iso_or_none(_now()),
                "file": str(self._flag_file.path),
            }
            if baseline:
                # The description is in flag_state already; 22 baseline rows carrying it is 8 KB
                # of prompt for "nothing changed".
                detail.pop("description", None)
                detail["why"] = "value observed when this server first started; not a change"
            entries.append(
                {
                    "occurred_at": snapshot.modified_at,
                    "source": FLAGD_SOURCE,
                    "kind": KIND_FLAG_BASELINE if baseline else KIND_FLAG_CHANGE,
                    "target": delta.key,
                    "previous_value": delta.previous,
                    "new_value": delta.new,
                    "detail": detail,
                    "_baseline": baseline,
                }
            )

        written = await self._writer.record_many(
            [
                {key: value for key, value in entry.items() if key != "_baseline"}
                for entry in entries
            ]
        )
        # A write that returned is proof Postgres is up, which /health reports.
        self._note_database(True)

        for delta, entry, row in zip(deltas, entries, written, strict=False):
            if delta.new is None:
                self._known.pop(delta.key, None)
            else:
                self._known[delta.key] = delta.new
            if not entry["_baseline"]:
                self.changes_recorded += 1
                self.last_change_at = snapshot.modified_at
                log.info(
                    "change_log #%s: %s %r -> %r at %s",
                    row.get("id"),
                    delta.key,
                    delta.previous,
                    delta.new,
                    row.get("occurred_at"),
                )


def _fingerprint(snapshot: FlagFileSnapshot) -> tuple[float, int, str]:
    """(mtime, size, content hash). The first two are what a cheap poll compares; the hash is
    what stops a touch, or a rewrite with identical content, counting as a change."""
    return snapshot.modified_at, snapshot.size, snapshot.digest


def _now() -> float:
    return datetime.now(UTC).timestamp()


def _iso_or_none(value: float | None) -> str | None:
    if value is None:
        return None
    return datetime.fromtimestamp(value, UTC).isoformat(timespec="seconds")
