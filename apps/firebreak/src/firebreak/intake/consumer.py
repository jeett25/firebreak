"""The alert stream and its consumer group.

The HTTP handler's only job is to put the payload on the Redis Stream and answer 202, so
Alertmanager is never kept waiting on a database or a model. This consumer then does the
slow part exactly once.

"Exactly once" is three mechanisms, not one, because each covers a different failure:

  * the **consumer group** means a crash leaves the message pending rather than consumed,
    and `claim_stale()` picks it up again;
  * the **partial unique index** on `runs` means two consumers racing on one outage produce
    one run;
  * **Sevline's `alertFingerprint` index** means a retried create returns the open incident
    instead of opening a second one.

The acknowledgement comes last, after the run row exists. An ack before that would turn a
crash into a silently dropped alert, which is the one failure an incident responder would
never forgive.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import ResponseError
from redis.exceptions import TimeoutError as RedisTimeout

from firebreak import config
from firebreak.db import pool, repo
from firebreak.events import bus
from firebreak.rag import graph
from firebreak.sevline import SevlineClient, SevlineError, SevlineUnavailable

from .alerts import AlertmanagerWebhook, summarise

logger = logging.getLogger(__name__)

# Redelivered to another consumer after this long without an ack. Longer than the longest
# plausible intake (a Sevline create plus a few retries), short enough that a killed
# container's alert is picked up while the incident is still happening.
CLAIM_AFTER_MS = 120_000
BLOCK_MS = 5_000


async def open_stream_redis() -> aioredis.Redis:
    """A Redis client of intake's own, configured for blocking reads.

    `XREADGROUP BLOCK 5000` holds the connection for five seconds by design, which is longer
    than redis-py's default socket timeout -- so the client gives up on a response the server
    has not finished waiting to send, and the loop logs a TimeoutError every few seconds while
    working perfectly well. Seen for real on the first live run.

    A separate client rather than a larger timeout on the shared one: the event bus publishes
    and wants to hear about a dead socket quickly, and a blocking consumer does not.
    """
    return aioredis.from_url(
        config.REDIS_URL,
        decode_responses=True,
        socket_timeout=BLOCK_MS / 1000 + 10,
        socket_connect_timeout=5,
        health_check_interval=30,
    )


async def publish_alert(client: aioredis.Redis, payload: dict[str, Any]) -> str:
    """Put one webhook on the stream. Returns the stream id."""
    return await client.xadd(
        config.ALERT_STREAM, {"payload": json.dumps(payload, default=str)}, maxlen=10_000
    )


async def ensure_group(client: aioredis.Redis) -> None:
    try:
        await client.xgroup_create(config.ALERT_STREAM, config.ALERT_GROUP, id="0", mkstream=True)
        logger.info("alert consumer group created", extra={"fields": {"group": config.ALERT_GROUP}})
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


class Intake:
    """Reads alerts off the stream and turns each group of them into a run.

    `start_run` is injected rather than imported so that the consumer can be exercised
    without the graph, and so the graph cannot import the consumer back.
    """

    def __init__(
        self,
        *,
        redis_client: aioredis.Redis,
        sevline: SevlineClient,
        start_run: Callable[[str], Awaitable[None]],
        consumer_name: str | None = None,
    ) -> None:
        self.redis = redis_client
        self.sevline = sevline
        self.start_run = start_run
        self.consumer = consumer_name or f"firebreak-{uuid.uuid4().hex[:8]}"
        self._task: asyncio.Task | None = None
        self._stopping = asyncio.Event()

    # --- lifecycle ---------------------------------------------------------------------

    async def start(self) -> None:
        await ensure_group(self.redis)
        self._task = asyncio.create_task(self._loop(), name="intake")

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
        logger.info("intake started", extra={"fields": {"consumer": self.consumer}})
        while not self._stopping.is_set():
            try:
                await self.claim_stale()
                await self.read_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                # A broken message must not stop the loop; the next alert still matters.
                logger.exception("intake loop error")
                await asyncio.sleep(2)

    # --- reading -----------------------------------------------------------------------

    async def read_once(self, block_ms: int = BLOCK_MS) -> int:
        """One blocking read. Returns how many messages were handled."""
        try:
            batches = await self.redis.xreadgroup(
                groupname=config.ALERT_GROUP,
                consumername=self.consumer,
                streams={config.ALERT_STREAM: ">"},
                count=10,
                block=block_ms,
            )
        except RedisTimeout:
            # An idle stream, not a fault: the read waited and nothing arrived.
            return 0
        return await self._handle_batches(batches)

    async def claim_stale(self) -> int:
        """Take over messages another consumer read and never acked."""
        try:
            _, messages, _ = await self.redis.xautoclaim(
                name=config.ALERT_STREAM,
                groupname=config.ALERT_GROUP,
                consumername=self.consumer,
                min_idle_time=CLAIM_AFTER_MS,
                count=10,
            )
        except ResponseError:
            return 0
        if not messages:
            return 0
        logger.info("claimed stale alerts", extra={"fields": {"count": len(messages)}})
        return await self._handle_batches([(config.ALERT_STREAM, messages)])

    async def _handle_batches(self, batches: Any) -> int:
        handled = 0
        for _stream, messages in batches or []:
            for message_id, fields in messages:
                await self._handle(message_id, fields)
                handled += 1
        return handled

    async def _handle(self, message_id: str, fields: dict[str, str]) -> None:
        raw = fields.get("payload", "")
        try:
            payload = AlertmanagerWebhook.model_validate_json(raw)
        except Exception:
            # Unparseable: ack it. Leaving it pending would have every consumer retry a
            # message that can never succeed.
            logger.exception("unparseable alert dropped", extra={"fields": {"id": message_id}})
            await self.redis.xack(config.ALERT_STREAM, config.ALERT_GROUP, message_id)
            return

        try:
            run_id, created = await self.ingest(payload)
        except Exception:
            # Left pending on purpose: xautoclaim retries it.
            logger.exception(
                "alert intake failed, left pending", extra={"fields": {"id": message_id}}
            )
            return

        await self.redis.xack(config.ALERT_STREAM, config.ALERT_GROUP, message_id)
        if created:
            # Started after the ack so a slow graph cannot stall the stream; the run row is
            # already durable, so a crash here is recovered by the startup sweep.
            await self.start_run(run_id)

    # --- the work ----------------------------------------------------------------------

    async def _correlated_group_key(self, facts: dict[str, Any]) -> str | None:
        """The group key of an open run this alert should join, or None to open its own.

        One broken dependency trips alerts all the way up its callers: a flag that breaks
        `payment` breaks `checkout` too, because checkout calls payment. Alertmanager groups by
        alert name and service, so those arrive as two groups, and each used to open a full
        investigation -- two sets of agents reaching the same conclusion about one outage, at
        twice the cost, and a human looking at two incidents for one problem.

        An alert joins an open run when its service is a neighbour of a service already under
        investigation, in the dependency graph the service catalog describes, and the run started
        within the window. The *oldest* such run wins, because the first alert is the one nearest
        the cause.

        Returning None is always safe: the alert opens its own run, which is the old behaviour.
        """
        services = [s for s in facts.get("services") or [] if s]
        if not services:
            return None

        # The alert's own services plus everything adjacent to them. A direct hit on a service
        # already under investigation counts too: two alert *names* for one service (error rate
        # and latency) are one outage, and were previously two runs.
        related = set(services)
        for service in services:
            try:
                related.update(graph.neighbours(service, config.KNOWLEDGE_ROOT))
            except Exception:  # pragma: no cover - a missing catalog must not stop intake
                logger.warning(
                    "service catalog unreadable, correlating on the alert's own services only",
                    extra={"fields": {"service": service}},
                )

        open_run = await repo.open_run_for_related_services(
            sorted(related), config.ALERT_CORRELATION_WINDOW_SECONDS
        )
        if open_run is None or open_run["group_key"] == facts["group_key"]:
            return None

        logger.info(
            "alert correlated into an open investigation",
            extra={
                "fields": {
                    "run_id": open_run["id"],
                    "joining_group_key": facts["group_key"],
                    "run_group_key": open_run["group_key"],
                    "run_services": open_run["services"],
                    "alert_services": services,
                }
            },
        )
        return str(open_run["group_key"])

    async def ingest(self, payload: AlertmanagerWebhook) -> tuple[str, bool]:
        """Attach these alerts to a run, opening one if this outage has none.

        Returns (run_id, created). `created` is True only when a new run was opened, so the
        caller starts the graph exactly once per outage.
        """
        facts = summarise(payload)
        run_id = f"run_{uuid.uuid4().hex[:12]}"

        # A payload with nothing firing is Alertmanager saying an outage ended. If a run is
        # open it is attached to it and recorded; if none is open there is nothing to
        # investigate, and opening one would spend a model's budget concluding that the thing
        # is no longer happening. Resolved alerts never close anything either (PROJECT.md 8.2).
        only_resolved = facts["firing"] == 0 and facts["resolved"] > 0

        if only_resolved:
            open_run = await repo.open_run_for_group(facts["group_key"])
            if open_run is None:
                logger.info(
                    "resolved alert with no open run: recorded, no investigation started",
                    extra={"fields": {"group_key": facts["group_key"]}},
                )
                return "", False
            run_id = open_run["id"]

        # One fault, one investigation. See `_correlated_group_key`.
        group_key = facts["group_key"]
        if not only_resolved and config.ALERT_CORRELATION:
            joined = await self._correlated_group_key(facts)
            if joined is not None:
                group_key = joined

        # Would this alert open a *new* investigation, or join one that exists? Only the first
        # is gated by the allow-list, and only when one is set.
        if not only_resolved and config.INTAKE_SERVICE_ALLOWLIST:
            joined_existing = group_key != facts["group_key"]
            already_open = joined_existing or await repo.open_run_for_group(group_key) is not None
            services = [s for s in facts.get("services") or [] if s]
            if not already_open and not (set(services) & config.INTAKE_SERVICE_ALLOWLIST):
                logger.info(
                    "alert ignored: no allow-listed service, and no run open to join",
                    extra={
                        "fields": {
                            "group_key": facts["group_key"],
                            "services": services,
                            "allowlist": sorted(config.INTAKE_SERVICE_ALLOWLIST),
                        }
                    },
                )
                return "", False

        for attempt in range(3):
            try:
                async with pool.pool().connection() as conn, conn.transaction():
                    run = await repo.claim_run_for_group(
                        conn,
                        group_key=group_key,
                        run_id=run_id,
                        title=facts["title"],
                        severity=facts["severity"],
                        services=facts["services"],
                        models={
                            "commander": config.COMMANDER_MODEL,
                            "specialist": config.SPECIALIST_MODEL,
                        },
                        # Which architecture investigates alerts on this deployment. Always
                        # `multi` in normal operation; the single-agent baseline is selected
                        # per run by the eval runner, not by a service-wide setting.
                        variant=config.GRAPH_VARIANT,
                    )
                    new_alerts = 0
                    for alert in payload.alerts:
                        if await repo.record_alert(
                            conn,
                            run_id=run["id"],
                            fingerprint=alert.fingerprint or group_key,
                            status=alert.status,
                            labels=alert.labels,
                            annotations=alert.annotations,
                            starts_at=alert.starts_at,
                            ends_at=alert.ends_at,
                        ):
                            new_alerts += 1
                break
            except repo.RunRaceLost:
                if attempt == 2:
                    raise
                await asyncio.sleep(0.1 * (attempt + 1))
        else:  # pragma: no cover - the loop always breaks or raises
            raise RuntimeError("could not claim a run")

        created = bool(run["created"])
        logger.info(
            "alert ingested",
            extra={
                "fields": {
                    "run_id": run["id"],
                    "created": created,
                    "group_key": group_key,
                    "correlated": group_key != facts["group_key"],
                    "new_alerts": new_alerts,
                    "firing": facts["firing"],
                    "resolved": facts["resolved"],
                }
            },
        )

        if created:
            await self._open_incident(run["id"], facts)
        elif new_alerts:
            # More alerts for a run already under way: say so on the timeline, so a human
            # watching sees the outage widening rather than a silent extra row in Postgres.
            await repo.enqueue(
                run["id"],
                "note",
                f"more-alerts-{facts['alert_fingerprint']}-{new_alerts}",
                {
                    "body": f"{new_alerts} more alert(s) joined this incident: {facts['title']}.",
                },
            )
            await bus.publish(
                run["id"],
                "run",
                {"runId": run["id"], "status": run["status"], "alertsAdded": new_alerts},
            )
        return run["id"], created

    async def _open_incident(self, run_id: str, facts: dict[str, Any]) -> None:
        """Open the Sevline incident for a new run.

        Done inline rather than through the outbox because the rest of the run needs the
        incident id: findings are addressed to it. If Sevline cannot be reached the run still
        starts -- `sevline_incident_id` stays null, the outbox keeps the findings, and
        the `open_run` graph node attaches one when Sevline returns.
        """
        try:
            incident = await self.sevline.create_incident(
                title=facts["title"],
                severity=facts["severity"],
                services=facts["services"],
                description=facts["description"],
                alert_fingerprint=facts["alert_fingerprint"],
            )
        except (SevlineError, SevlineUnavailable) as exc:
            logger.warning(
                "could not open the Sevline incident; the run continues without it",
                extra={"fields": {"run_id": run_id, "err": str(exc)}},
            )
            return

        body = incident.get("incident", incident)
        await repo.update_run(
            run_id,
            sevline_incident_id=str(body.get("id") or body.get("_id") or ""),
            sevline_key=str(body.get("key") or ""),
        )
        logger.info(
            "incident open",
            extra={
                "fields": {
                    "run_id": run_id,
                    "key": body.get("key"),
                    # 201 is a new incident, 200 an existing one matched by fingerprint.
                    "reused": incident.get("_status") == 200,
                }
            },
        )
