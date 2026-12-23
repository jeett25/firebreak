"""The outbox delivery worker.

Takes due rows oldest first and posts them to Sevline. The retry policy is the interesting
part, and it has one rule worth stating: **a refusal is not a failure.** Sevline answering
400 because a finding's title is too long will answer 400 for ever, so retrying it is a loop
that never ends and never alerts anybody. Those rows are marked `dead` with the reason, and
only connection failures, 429s and 5xx are retried.

Delivery is in id order per run, with a failure stopping that run's queue rather than
skipping past it. Findings arriving out of order would be read by a human as a different
investigation from the one that happened.
"""

from __future__ import annotations

import asyncio
import logging
import random
from typing import Any

from firebreak.db import repo
from firebreak.sevline import SevlineClient, SevlineError, SevlineUnavailable

logger = logging.getLogger(__name__)

POLL_SECONDS = 2.0
MAX_ATTEMPTS = 8
# 2s, 4s, 8s ... capped. Jittered so a Sevline restart does not meet every queued row at once.
BASE_BACKOFF = 2.0
MAX_BACKOFF = 120.0


def backoff_seconds(attempts: int) -> float:
    delay = min(BASE_BACKOFF * (2 ** max(0, attempts - 1)), MAX_BACKOFF)
    return delay * (0.7 + random.random() * 0.6)


class OutboxWorker:
    def __init__(self, sevline: SevlineClient, *, poll_seconds: float = POLL_SECONDS) -> None:
        self.sevline = sevline
        self.poll_seconds = poll_seconds
        self._task: asyncio.Task | None = None
        self._stopping = asyncio.Event()

    async def start(self) -> None:
        # A row left 'sending' by a crash would otherwise sit there for ever.
        requeued = await repo.requeue_stuck()
        if requeued:
            logger.info("requeued stuck outbox rows", extra={"fields": {"count": requeued}})
        self._task = asyncio.create_task(self._loop(), name="outbox")

    async def stop(self) -> None:
        self._stopping.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        logger.info("outbox worker started")
        while not self._stopping.is_set():
            try:
                delivered = await self.drain_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("outbox loop error")
                delivered = 0
            if not delivered:
                await asyncio.sleep(self.poll_seconds)

    async def drain_once(self) -> int:
        """Deliver every row that is due. Returns how many were delivered."""
        rows = await repo.claim_due()
        if not rows:
            return 0
        delivered = 0
        # One run's rows in order: a later finding must not land before an earlier one.
        blocked: set[str] = set()
        for row in rows:
            if row["run_id"] in blocked:
                await repo.mark_failed(row["id"], "waiting behind an earlier row", 1.0)
                continue
            if await self.deliver(row):
                delivered += 1
            else:
                blocked.add(row["run_id"])
        return delivered

    async def deliver(self, row: dict[str, Any]) -> bool:
        """One row. True if it is finished with -- delivered or permanently refused."""
        run = await repo.get_run(row["run_id"])
        incident_id = (run or {}).get("sevline_incident_id") or ""
        if not incident_id:
            # The incident does not exist yet (Sevline was down at intake). Wait for it
            # rather than failing: `attach_incident` fills it in when Sevline returns.
            await repo.mark_failed(
                row["id"], "the Sevline incident is not open yet", backoff_seconds(row["attempts"])
            )
            return False

        try:
            if row["kind"] == "finding":
                await self.sevline.add_finding(incident_id, row["payload"])
            elif row["kind"] == "note":
                await self.sevline.add_note(incident_id, row["payload"]["body"])
            else:
                await repo.mark_failed(row["id"], f"unknown outbox kind {row['kind']!r}", None)
                return True
        except SevlineUnavailable as exc:
            await repo.mark_failed(row["id"], str(exc), backoff_seconds(row["attempts"]))
            return False
        except SevlineError as exc:
            if not exc.retryable:
                # Refused for a reason that will not change. Dropped loudly, not retried.
                logger.warning(
                    "Sevline refused an outbox row permanently",
                    extra={
                        "fields": {
                            "id": row["id"],
                            "run_id": row["run_id"],
                            "kind": row["kind"],
                            "err": str(exc),
                        }
                    },
                )
                await repo.mark_failed(row["id"], str(exc), None)
                return True
            if row["attempts"] >= MAX_ATTEMPTS:
                await repo.mark_failed(row["id"], f"gave up after {row['attempts']}: {exc}", None)
                return True
            await repo.mark_failed(row["id"], str(exc), backoff_seconds(row["attempts"]))
            return False

        await repo.mark_delivered(row["id"])
        return True


async def attach_incident(sevline: SevlineClient, run_id: str, facts: dict[str, Any]) -> bool:
    """Open the Sevline incident for a run that started without one.

    Called by the startup sweep. The create is idempotent on the alert fingerprint, so this
    cannot produce a second incident for an outage that already has one.
    """
    try:
        incident = await sevline.create_incident(
            title=facts["title"],
            severity=facts["severity"],
            services=facts["services"],
            description=facts.get("description", ""),
            alert_fingerprint=facts["alert_fingerprint"],
        )
    except (SevlineError, SevlineUnavailable):
        return False
    body = incident.get("incident", incident)
    await repo.update_run(
        run_id,
        sevline_incident_id=str(body.get("id") or body.get("_id") or ""),
        sevline_key=str(body.get("key") or ""),
    )
    return True
