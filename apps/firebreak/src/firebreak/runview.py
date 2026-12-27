"""One run, as JSON, in one place.

The agent endpoint and the replay recorder need the same document: everything about a run,
flattened out of four tables into the shape the investigation panel already reads. It lived in
`api/stream.py` until Session 9 gave it a second caller, and two copies of this would be two
copies that drift -- a replay that rendered slightly differently from the live page would be a
bug nobody noticed until the demo.

`bundle()` adds the one thing a replay needs and a live page does not: the event log with a
millisecond offset per event, measured from the run's first event. That offset is the entire
playback mechanism -- a replay is the event stream, replayed against a clock the viewer
controls, through the same reducer that applies it live.
"""

from __future__ import annotations

from typing import Any

from firebreak import config
from firebreak.db import repo


async def snapshot(run: dict[str, Any]) -> dict[str, Any]:
    """The whole run, for a page load, a reload or a recording."""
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
            "variant": run.get("variant", "multi"),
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
            "postmortem": run.get("postmortem"),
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


async def bundle(run: dict[str, Any]) -> dict[str, Any]:
    """The run plus its event log, each event stamped with its offset from the first one.

    Absolute times are kept too, so a recording can still be read as a record of when things
    happened; the offset is what the player uses, because a replay starts whenever somebody
    presses play.
    """
    events = await repo.events_since(run["id"], 0)
    first = events[0]["at"] if events else run["started_at"]
    return {
        "run": await snapshot(run),
        "events": repo.json_safe(
            [
                {
                    "seq": event["seq"],
                    "type": event["type"],
                    "data": event["data"],
                    "at": event["at"],
                    "offsetMs": int((event["at"] - first).total_seconds() * 1000),
                }
                for event in events
            ]
        ),
    }
