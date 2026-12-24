"""The sweeper that expires proposals nobody answered.

This closes the gap the Session 7 notes recorded: `expired` was in the ActionRequest state
machine and nothing could ever move an action into it, so a tier 2 proposal that no responder
saw would sit as `proposed` for ever and its run would sit inside `interrupt()` for just as
long. From the outside that is indistinguishable from a run that died -- the panel says
"waiting for approval" either way -- which is the single most misleading thing an incident
tool can say.

What it does, every `APPROVAL_SWEEP_SECONDS`: find runs that have been `awaiting_approval`
longer than `ACTION_EXPIRY_SECONDS`, tell Sevline the action expired, and resume the run with
an `expired` decision so the graph escalates with the evidence it has.

Two ordering decisions are load-bearing:

**Sevline first, then the resume.** If the resume ran first, the graph would escalate and
finish while the approval card still offered Approve and Reject -- and a responder clicking
Approve on a finished run would get an action that executes with nobody watching it. Expiring
the record first closes the card, and Sevline's own state machine then refuses a decision on
an `expired` action, so the race cannot be won from the other side either.

**A failure to expire does not resume.** If Sevline will not accept the expiry, the run stays
paused and the sweeper tries again on the next pass. A paused run is recoverable; a run that
escalated while its action is still approvable is not.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from firebreak import config
from firebreak.db import repo
from firebreak.outbox import writes
from firebreak.sevline import SevlineError, SevlineUnavailable

logger = logging.getLogger(__name__)


class ApprovalSweeper:
    """One background task for the process. Started after the graph, stopped before it."""

    def __init__(self, sevline: Any, resume: Any) -> None:
        self.sevline = sevline
        # `Runner.resume`, injected rather than imported, so this module has no opinion about
        # how a run is continued and can be driven by a test with a fake.
        self._resume = resume
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop(), name="approval-sweeper")
            logger.info(
                "approval sweeper started",
                extra={
                    "fields": {
                        "expiry_seconds": config.ACTION_EXPIRY_SECONDS,
                        "every_seconds": config.APPROVAL_SWEEP_SECONDS,
                    }
                },
            )

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def _loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(config.APPROVAL_SWEEP_SECONDS)
                expired = await self.sweep()
                if expired:
                    logger.info("expired stale approvals", extra={"fields": {"count": expired}})
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - a sweeper that dies silently is worse
                logger.exception("the approval sweep failed; it will run again")

    async def sweep(self) -> int:
        """One pass. Returns how many proposals were expired."""
        stale = await repo.runs_awaiting_approval(config.ACTION_EXPIRY_SECONDS)
        expired = 0
        for run in stale:
            action_id = run["action_request_id"]
            hours = config.ACTION_EXPIRY_SECONDS / 3600
            reason = (
                f"No one approved or rejected this within {hours:.0f} hours, so Firebreak "
                "stopped waiting. The evidence is on the incident; nothing was changed."
            )
            try:
                await self.sevline.expire_action(action_id, reason)
            except SevlineUnavailable as exc:
                # Try again next pass. The run stays paused, which is the recoverable state.
                logger.warning(
                    "could not expire a stale approval; leaving the run paused",
                    extra={"fields": {"run_id": run["id"], "action": action_id, "error": str(exc)}},
                )
                continue
            except SevlineError as exc:
                # A 422 here means somebody decided it between the query and this call, and
                # the webhook is already on its way. Nothing to do and nothing wrong.
                logger.info(
                    "Sevline refused the expiry; the action was probably just decided",
                    extra={"fields": {"run_id": run["id"], "action": action_id, "error": str(exc)}},
                )
                continue

            await writes.queue_note(run["id"], f"expired:{action_id}", reason)
            resumed = await self._resume(
                run["id"],
                {"decision": "expired", "reason": reason, "by": "firebreak", "actionId": action_id},
            )
            expired += 1
            logger.info(
                "approval expired",
                extra={"fields": {"run_id": run["id"], "action": action_id, "resumed": resumed}},
            )
        return expired
