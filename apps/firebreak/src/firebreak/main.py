"""The Firebreak service.

Startup is written to **degrade rather than refuse**. Postgres missing, Redis missing, no
model key, an MCP server that will not answer -- each is recorded in `degraded` and reported
by `/health`, and the process still starts. The reason is in PROJECT.md section 4.2: when
Firebreak is unwell the human incident tracker must keep working and must be able to say
*why* the AI responder is unavailable. A container that exits on a missing dependency can
say nothing at all.

The order matters. Postgres first, because the checkpointer and every repository need it.
Then Redis, the tool registry and the graph. Intake starts last, because accepting an alert
before the graph can run it would mean acknowledging work nobody is going to do.
"""

from __future__ import annotations

import contextlib
import logging
import time
from collections.abc import AsyncIterator

from fastapi import FastAPI

from firebreak import config
from firebreak.api import alerts, health, webhooks
from firebreak.api.deps import Services
from firebreak.api.stream import router as stream_router
from firebreak.approvals import ApprovalSweeper
from firebreak.db import pool
from firebreak.events import bus
from firebreak.graph.runner import Runner
from firebreak.log import configure_logging
from firebreak.outbox.worker import OutboxWorker
from firebreak.postmortem import PostmortemWriter
from firebreak.rag import embed, ingest
from firebreak.rag.learn import Learner
from firebreak.remediation import RemediationClient
from firebreak.sevline import SevlineClient
from firebreak.telemetry import tracing
from firebreak.tools import cassette
from firebreak.tools.mcp import ToolRegistry

logger = logging.getLogger(__name__)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    degraded: dict[str, str] = {}
    sevline = SevlineClient()
    remediation = RemediationClient()
    # A cassette is a per-run choice, so it comes from the environment of *this* process: an
    # eval run starts the service with CASSETTE_MODE set, and a deployment never does.
    tape = None
    if config.CASSETTE_MODE in (cassette.RECORD, cassette.REPLAY):
        tape = cassette.Cassette.open(config.CASSETTE_PATH, config.CASSETTE_MODE)
        logger.info("cassette active", extra={"fields": tape.summary()})
    registry = ToolRegistry(tape=tape)
    runner = Runner(registry, sevline, remediation)
    redis_client = None
    intake = None
    outbox = None
    sweeper = None
    postmortem = None
    learner = None

    if not config.DATABASE_URL:
        degraded["postgres"] = "DATABASE_URL is not set"
    else:
        try:
            await pool.open_pool()
            await runner.prepare()
        except Exception as exc:  # noqa: BLE001 - reported, not fatal
            degraded["postgres"] = f"{type(exc).__name__}: {exc}"
            logger.exception("could not open Postgres; Firebreak starts degraded")

    try:
        redis_client = await bus.open_redis()
        await redis_client.ping()
    except Exception as exc:  # noqa: BLE001
        degraded["redis"] = f"{type(exc).__name__}: {exc}"
        redis_client = None
        logger.exception("could not reach Redis; alerts cannot be accepted")

    if not sevline.has_token:
        degraded["sevline"] = "SEVLINE_SERVICE_TOKEN is not set; run `make token`"
    if not config.GROQ_API_KEY:
        degraded["model"] = "GROQ_API_KEY is not set; runs will escalate immediately"
    if config.REPLAY_MODE:
        # Not a fault: a deliberate configuration, reported in the same place so that
        # "why is nothing happening?" has one answer to read.
        degraded["mode"] = "DEMO_MODE=replay: recorded runs only. Intake and live actions are off"

    if not remediation.configured:
        # Not fatal, and worth being precise about what is lost: Firebreak still investigates,
        # still reaches a conclusion and still writes it to the incident. What it cannot do is
        # propose a fix for approval, because the dry run that fills the approval card comes
        # from the remediation service. So those runs escalate with the diagnosis instead.
        degraded["remediation"] = (
            "REMEDIATION_A2A_URL is not set; runs escalate with a diagnosis instead of proposing "
            "a fix for approval"
        )

    tracing.configure()

    # Loaded eagerly so a dead tool server is a log line at boot rather than a surprise
    # three minutes into an incident.
    loaded = await registry.load_all()
    if registry.errors:
        degraded["mcp"] = ", ".join(f"{k}: {v}" for k, v in registry.errors.items())

    # Retrieval. Both steps are best-effort for the same reason everything else here is: an
    # incident with no runbooks is worse served by a service that refused to start than by one
    # that investigates with three specialists instead of four.
    corpus: dict[str, object] = {}
    if "postgres" not in degraded:
        models_ready = await embed.warm()
        if not all(models_ready.values()):
            degraded["retrieval"] = ", ".join(
                f"{k} model unavailable" for k, ok in models_ready.items() if not ok
            )
        try:
            # On every start. It is a hash comparison per chunk when nothing changed, so the
            # cost of doing it always is far below the cost of a human forgetting to.
            corpus = await ingest.ingest(config.KNOWLEDGE_ROOT)
            if not corpus.get("chunks"):
                degraded["corpus"] = f"no documents found at {config.KNOWLEDGE_ROOT}"
        except Exception as exc:  # noqa: BLE001
            degraded["corpus"] = f"{type(exc).__name__}: {exc}"
            logger.exception("corpus ingest failed; knowledge retrieval will find nothing")

    if "postgres" not in degraded:
        # Both are driven by Sevline webhooks rather than by a timer, so there is nothing to
        # start -- but both need Postgres (the run and the chunks table), which is why they
        # are created here and not beside the clients above.
        postmortem = PostmortemWriter(sevline)
        learner = Learner(sevline)
        if config.OUTBOX_ENABLED:
            outbox = OutboxWorker(sevline)
            await outbox.start()
        # Started before intake, so a stale approval left by a restart is expired before any
        # new alert arrives and competes for the one model quota.
        sweeper = ApprovalSweeper(sevline, runner.resume)
        await sweeper.start()
        if config.INTAKE_ENABLED and not config.REPLAY_MODE and redis_client is not None:
            from firebreak.intake.consumer import Intake

            intake = Intake(redis_client=redis_client, sevline=sevline, start_run=runner.start)
            await intake.start()
        # Runs interrupted by a restart resume from their checkpoints.
        resumed = await runner.sweep()
        if resumed:
            logger.info("resumed interrupted runs", extra={"fields": {"count": resumed}})

    app.state.corpus = corpus
    app.state.services = Services(
        redis=redis_client,
        sevline=sevline,
        remediation=remediation,
        registry=registry,
        runner=runner,
        intake=intake,
        outbox=outbox,
        sweeper=sweeper,
        postmortem=postmortem,
        learner=learner,
        started_at=time.monotonic(),
        degraded=degraded,
    )
    logger.info(
        "firebreak started",
        extra={
            "fields": {
                "degraded": sorted(degraded),
                "mcp_tools": {server: len(tools) for server, tools in loaded.items()},
                "specialists": runner.specialists(),
            }
        },
    )

    try:
        yield
    finally:
        # Intake first: stop taking work before stopping the things that do it.
        if intake is not None:
            await intake.stop()
            # Intake owns this one, so intake closes it.
            await intake.redis.aclose()
        if sweeper is not None:
            await sweeper.stop()
        await runner.stop()
        if outbox is not None:
            await outbox.stop()
        await remediation.aclose()
        await sevline.aclose()
        await bus.close_redis()
        await pool.close_pool()
        # Written at the end rather than per call: a recording is only useful whole, and a
        # half-written tape that looks complete is worse than no tape.
        if tape is not None and tape.mode == cassette.RECORD:
            tape.save()
            logger.info("cassette written", extra={"fields": tape.summary()})
        logger.info("firebreak stopped")


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(title="Firebreak", lifespan=lifespan)
    app.include_router(health.router)
    app.include_router(alerts.router)
    app.include_router(webhooks.router)
    app.include_router(stream_router)
    return app


app = create_app()
