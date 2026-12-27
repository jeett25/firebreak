"""The run event bus: durable in Postgres, live over Redis.

`publish()` does both, in that order. Postgres first, because the `seq` it assigns is the
event's identity -- the SSE `id:` a browser sends back as `Last-Event-ID` -- and a message
delivered before it had a sequence number could not be caught up on. Redis second, as a
best-effort nudge: if the publish fails the event is still on the log and the next reader
replays it, so a Redis blip costs latency, never an event.

Event types are the contract the UI's reducer already implements (see
apps/sevline-web/src/api/useAgentRun.js): run, plan, step, tool_call, finding, hypotheses,
proposal, cost. Nothing here invents a new one.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import redis.asyncio as aioredis

from firebreak import config
from firebreak.db import repo

logger = logging.getLogger(__name__)

# Every type the graph may publish. The check below is deliberate -- a typo here used to be
# an event that vanished -- but it is also a trap: a node that publishes a type nobody added
# raises *after* its side effect has landed. That is exactly how Session 8's first live run
# died, having already created the ActionRequest in Sevline. Add the type with the node.
EVENT_TYPES = frozenset(
    {
        "run",
        "plan",
        "step",
        "tool_call",
        "finding",
        "hypotheses",
        "proposal",
        "cost",
        "error",
        # The human-in-the-loop tail (Session 8).
        "action",
        "execution",
        "verification",
    }
)

_redis: aioredis.Redis | None = None


def channel(run_id: str) -> str:
    return f"firebreak:run:{run_id}:events"


async def open_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(config.REDIS_URL, decode_responses=True)
    return _redis


def redis_if_open() -> aioredis.Redis | None:
    return _redis


async def close_redis() -> None:
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None


async def reachable(budget: float = 2.0) -> bool:
    if _redis is None:
        return False
    try:
        async with asyncio.timeout(budget):
            return bool(await _redis.ping())
    except Exception:
        return False


async def publish(run_id: str, event_type: str, data: Any) -> dict[str, Any]:
    """Append one event and announce it. Returns the stored row, `seq` included."""
    if event_type not in EVENT_TYPES:
        raise ValueError(f"unknown event type {event_type!r}; add it to EVENT_TYPES first")
    row = await repo.append_event(run_id, event_type, data)
    message = {
        "seq": row["seq"],
        "type": row["type"],
        "data": row["data"],
        "at": row["at"].isoformat(),
    }
    client = redis_if_open()
    if client is not None:
        try:
            await client.publish(channel(run_id), json.dumps(message, default=str))
        except Exception as exc:  # noqa: BLE001 - a nudge is allowed to fail
            logger.warning(
                "event published to the log but not to redis",
                extra={"fields": {"run_id": run_id, "seq": row["seq"], "err": str(exc)}},
            )
    return message


async def follow(run_id: str, after_seq: int = 0) -> AsyncIterator[dict[str, Any]]:
    """Every event after `after_seq`, then every new one.

    Subscribing *before* the catch-up read is what closes the gap: an event written between
    the read and the subscribe would otherwise be lost, so instead it arrives twice and the
    `seq` filter drops the duplicate.
    """
    client = await open_redis()
    pubsub = client.pubsub(ignore_subscribe_messages=True)
    await pubsub.subscribe(channel(run_id))
    try:
        highest = after_seq
        for row in await repo.events_since(run_id, after_seq):
            highest = row["seq"]
            yield {
                "seq": row["seq"],
                "type": row["type"],
                "data": row["data"],
                "at": row["at"].isoformat(),
            }
        async for raw in pubsub.listen():
            if raw.get("type") != "message":
                continue
            try:
                message = json.loads(raw["data"])
            except (ValueError, TypeError):
                continue
            if message.get("seq", 0) <= highest:
                continue
            highest = message["seq"]
            yield message
    finally:
        await pubsub.unsubscribe(channel(run_id))
        await pubsub.aclose()
