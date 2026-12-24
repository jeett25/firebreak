"""The browser-facing agent endpoints.

Everything here is behind Caddy's `forward_auth`, so a request that arrives has already been
checked against a Sevline session; the headers Caddy copies say who it is. No capability
check is made here because every route is read-only -- there is nothing on this surface a
signed-in user could do that they could not do by reading the incident.

The stream is server-sent events, with the same catch-up contract Sevline's own stream uses:
`Last-Event-ID` replays everything after that sequence number, so a reconnect loses nothing.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from firebreak import config
from firebreak.db import repo
from firebreak.events import bus

from .deps import Services, services

# `Annotated` rather than a default value: a Depends() in a parameter default is evaluated
# at import time, which ruff flags and FastAPI no longer needs.
Svc = Annotated[Services, Depends(services)]

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/agent")

# Sent if nothing happens for this long, so a proxy does not time the connection out and the
# browser can tell "quiet" from "broken".
HEARTBEAT_SECONDS = 20.0


def _sse(event: dict[str, Any]) -> str:
    return (
        f"id: {event['seq']}\n"
        f"event: {event['type']}\n"
        f"data: {json.dumps(event['data'], default=str)}\n\n"
    )


async def _run_for(incident_id: str) -> dict[str, Any]:
    run = await repo.get_run_by_incident(incident_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Firebreak has no run for this incident")
    return run


@router.get("/incidents/{incident_id}/run")
async def get_run(incident_id: str, _: Svc) -> dict[str, Any]:
    """The whole run, for a page load or a reload.

    The UI reads this first and then opens the stream from `lastEventId`, which is how a page
    opened an hour after a run finished shows the complete investigation without replaying a
    thousand events.
    """
    run = await _run_for(incident_id)
    findings = await repo.run_findings(run["id"])
    events = await repo.events_since(run["id"], 0)
    cost = await repo.cost_total(run["id"])
    tool_calls = [e["data"] for e in events if e["type"] == "tool_call"]
    steps: dict[str, dict[str, Any]] = {}
    for event in events:
        if event["type"] == "step":
            steps.setdefault(event["data"]["id"], {}).update(event["data"])

    return repo.json_safe(
        {
            "runId": run["id"],
            "status": run["status"],
            "incident": run["sevline_key"],
            "startedAt": run["started_at"],
            "finishedAt": run["finished_at"],
            "model": run["models"],
            "plan": run["plan"],
            "steps": list(steps.values()),
            "toolCalls": {call["id"]: call for call in tool_calls},
            "findings": [
                {
                    "id": f["finding_id"],
                    "agent": f["agent"],
                    "kind": f["kind"],
                    "title": f["title"],
                    "body": f["body"],
                    "confidence": f["confidence"],
                    "toolCallIds": f["tool_call_ids"],
                    "data": f["data"],
                }
                for f in findings
            ],
            "hypotheses": run["hypotheses"] or [],
            "proposal": run["proposal"],
            # The human-in-the-loop tail (Session 8). `actionRequestId` is what lets the UI
            # tie the agent panel's proposal to the approval card above it -- without it the
            # two are the same action described twice with no link between them.
            "actionRequestId": run["action_request_id"],
            "decision": run["decision"],
            "execution": run["execution"],
            "verification": run["verification"],
            "escalation": run["escalation"],
            "error": run["error"],
            "cost": {
                "tokensIn": cost["tokens_in"],
                "tokensOut": cost["tokens_out"],
                "usd": round(float(cost["usd"]), 4),
                "llmCalls": cost["calls"],
                "toolCalls": len(tool_calls),
                # So a finished run still shows how close it came to its budget. Read from
                # config rather than stored per run: the cap is a deployment setting, and a
                # run that was cut off by it says so in its escalation anyway.
                "capUsd": config.RUN_COST_CAP_USD,
                "wallMs": int(
                    ((run["finished_at"] or run["started_at"]) - run["started_at"]).total_seconds()
                    * 1000
                ),
            },
            "lastEventId": events[-1]["seq"] if events else 0,
        }
    )


@router.get("/incidents/{incident_id}/stream")
async def stream_run(
    incident_id: str,
    request: Request,
    _: Svc,
    last_event_id: str | None = Header(None, alias="Last-Event-ID"),
    after: int = 0,
) -> StreamingResponse:
    """Resume point from either source.

    The browser's `EventSource` cannot set a request header, so the first connection passes
    `?after=` from the snapshot it has already applied. Its automatic reconnects *do* send
    `Last-Event-ID`, which is why both are read and the larger wins: a reconnect must never
    rewind to the stale `after` still sitting in the URL.
    """
    run = await _run_for(incident_id)
    resume = max(0, after)
    if last_event_id:
        try:
            resume = max(resume, int(last_event_id))
        except ValueError:
            pass
    after = resume

    async def events() -> AsyncIterator[str]:
        # Named so a dead client is recognisable in the logs.
        logger.info(
            "agent stream open",
            extra={"fields": {"run_id": run["id"], "after": after}},
        )
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue(maxsize=256)

        async def pump() -> None:
            try:
                async for event in bus.follow(run["id"], after):
                    await queue.put(event)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("agent stream pump failed")
            finally:
                await queue.put(None)

        pumping = asyncio.create_task(pump(), name=f"stream:{run['id']}")
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_SECONDS)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if event is None:
                    break
                yield _sse(event)
        finally:
            pumping.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await pumping
            logger.info("agent stream closed", extra={"fields": {"run_id": run["id"]}})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            # Caddy is told to flush this route, but a second proxy in front would buffer.
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/runs")
async def list_runs(_: Svc, limit: int = 20) -> dict[str, Any]:
    """Recent runs. Used for debugging now and by the replays page in Session 9."""
    runs = await repo.list_runs(limit=limit)
    return repo.json_safe(
        {
            "runs": [
                {
                    "runId": run["id"],
                    "status": run["status"],
                    "incident": run["sevline_key"],
                    "title": run["title"],
                    "severity": run["severity"],
                    "startedAt": run["started_at"],
                    "finishedAt": run["finished_at"],
                }
                for run in runs
            ]
        }
    )


@router.get("/replays")
async def list_replays(_: Svc) -> dict[str, Any]:
    """Recorded runs for the public demo. Session 9 fills this in."""
    return {"replays": [], "note": "Replay recording arrives in Session 9."}


@router.get("/evals/latest")
async def latest_eval(_: Svc) -> dict[str, Any]:
    """The newest eval report. Session 10 fills this in."""
    return {"report": None, "note": "Evals arrive in Session 10."}
