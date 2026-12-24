"""The service: A2A routes, a health endpoint, and the one startup rule that is not lenient.

Every other service in Firebreak is written to start degraded and say why. This one starts
degraded too -- an unreachable Prometheus means it cannot verify, an unmounted socket means
it cannot restart, and both are reported rather than fatal -- with exactly one exception:

    a policy file that cannot be parsed stops the process.

That asymmetry is deliberate. A remediation service that cannot say what it is allowed to do
must not be reachable, because the gate it exists to enforce is the gate that failed to load.
Everything else degrades to "that action is unavailable, and here is why", which is an answer.
A missing policy would degrade to "I don't know", and this is not a service that gets to say
that.

The A2A routes are assembled from the SDK's route factories (protocol 1.0; the 0.3-era
`A2AStarletteApplication` is gone) and attached to a FastAPI app with
`add_a2a_routes_to_fastapi`, so the JSON-RPC endpoint and the card show up in `/docs` beside
`/health`.
"""

from __future__ import annotations

import contextlib
import logging
import time
from collections.abc import AsyncIterator
from typing import Any

from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import (
    add_a2a_routes_to_fastapi,
    create_agent_card_routes,
    create_jsonrpc_routes,
)
from a2a.server.tasks import InMemoryTaskStore
from a2a.utils.constants import AGENT_CARD_WELL_KNOWN_PATH
from fastapi import FastAPI

from . import card, config, policy
from .changelog import ChangeLogWriter
from .effects.containers import ContainerControl
from .effects.flags import FlagWriter
from .executor import RemediationExecutor
from .log import configure_logging
from .narrator import Narrator
from .runner import Remediator
from .sevline import SevlineClient
from .verify import Verifier

logger = logging.getLogger(__name__)

# The JSON-RPC endpoint. Root, which is the SDK's default and what the card advertises.
RPC_PATH = "/"


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    state = app.state.remediation
    try:
        yield
    finally:
        await state["sevline"].aclose()
        await state["verifier"].aclose()
        await state["containers"].aclose()
        logger.info("remediation stopped")


def build_state() -> dict[str, Any]:
    """Everything the process holds, built once. Raises `PolicyInvalid` on a bad policy."""
    loaded = policy.load(config.POLICY_PATH)
    flags = FlagWriter(config.FLAGD_FILE)
    containers = ContainerControl(config.DOCKER_SOCKET)
    sevline = SevlineClient()
    verifier = Verifier()
    changelog = ChangeLogWriter()
    narrator = Narrator()

    degraded: dict[str, str] = {}
    if not sevline.has_token:
        # The sharpest degradation there is: with no token this service cannot confirm an
        # approval, so every execute refuses. Said at boot, not at the moment it matters.
        degraded["sevline"] = (
            "SEVLINE_SERVICE_TOKEN is not set, so no approval can be confirmed and every "
            "execute_action will refuse. Issue one with `make token ARGS=--name=remediation`."
        )
    if not changelog.configured:
        degraded["changelog"] = "DATABASE_URL is not set; changes will not be attributed"
    if not containers.configured:
        degraded["docker"] = (
            f"no socket at {config.DOCKER_SOCKET}; restart_service is unavailable"
        )
    if not flags.writable():
        degraded["flags"] = (
            f"{config.FLAGD_FILE} is not writable; flag actions are unavailable. The lab may "
            "not be running, or the mount may be read-only."
        )
    if not narrator.available:
        degraded["narrator"] = narrator.last_error

    remediator = Remediator(
        policy=loaded,
        flags=flags,
        containers=containers,
        sevline=sevline,
        verifier=verifier,
        changelog=changelog,
    )
    return {
        "policy": loaded,
        "flags": flags,
        "containers": containers,
        "sevline": sevline,
        "verifier": verifier,
        "changelog": changelog,
        "narrator": narrator,
        "remediator": remediator,
        "executor": RemediationExecutor(remediator, narrator),
        "degraded": degraded,
        "started_at": time.monotonic(),
    }


def create_app() -> FastAPI:
    configure_logging()
    state = build_state()
    agent_card = card.build(config.PUBLIC_URL, RPC_PATH)

    handler = DefaultRequestHandler(
        agent_executor=state["executor"],
        # In memory, and that is a real limitation rather than a shortcut: task history is
        # lost on restart. It is acceptable because the record that matters is Sevline's
        # ActionRequest, which this service reports every state change to, and the A2A task
        # is only the transport for one call. A second replica would need the SQL store --
        # but a second replica must not hold the write mount anyway.
        task_store=InMemoryTaskStore(),
        agent_card=agent_card,
    )

    app = FastAPI(
        title="Firebreak Remediation",
        description=agent_card.description,
        version=config.VERSION,
        lifespan=lifespan,
    )
    app.state.remediation = state

    @app.get("/health", tags=["Operations"])
    async def health() -> dict[str, Any]:
        """Liveness plus the truth about what this service can currently do.

        Each dependency is probed and reported as information; none of them makes the service
        unhealthy. The one thing that would -- an unloadable policy -- has already stopped
        the process before this endpoint exists.
        """
        flags: FlagWriter = state["flags"]
        return {
            "status": "ok",
            "service": config.SERVICE_NAME,
            "version": config.VERSION,
            "uptimeSeconds": round(time.monotonic() - state["started_at"], 1),
            "policy": {
                "version": state["policy"].version,
                "file": config.POLICY_PATH,
                "enabledActions": sorted(
                    name for name, entry in state["policy"].actions.items() if entry.enabled
                ),
                "disabledActions": {
                    name: entry.disabled_reason
                    for name, entry in state["policy"].actions.items()
                    if not entry.enabled
                },
                "autoApproveUpToTier": state["policy"].auto_approve_up_to_tier,
                "maxExecutionsPerHour": state["policy"].max_executions_per_hour,
            },
            "writePaths": {
                "flagFile": config.FLAGD_FILE,
                "flagFileWritable": flags.writable(),
                "dockerSocket": config.DOCKER_SOCKET,
                "dockerReachable": await state["containers"].reachable(),
            },
            "dependencies": {
                "sevlineReachable": await state["sevline"].reachable(),
                "sevlineTokenConfigured": state["sevline"].has_token,
                "prometheusReachable": await state["verifier"].reachable(),
                "changeLogReachable": await state["changelog"].reachable(),
                "narrator": state["narrator"].model_name if state["narrator"].available else None,
            },
            "skills": [skill.id for skill in agent_card.skills],
            "degraded": state["degraded"],
        }

    add_a2a_routes_to_fastapi(
        app,
        agent_card_routes=create_agent_card_routes(agent_card, card_url=AGENT_CARD_WELL_KNOWN_PATH),
        jsonrpc_routes=create_jsonrpc_routes(handler, rpc_url=RPC_PATH),
    )

    logger.info(
        "remediation started",
        extra={
            "fields": {
                "policy_version": state["policy"].version,
                "enabled": sorted(
                    n for n, e in state["policy"].actions.items() if e.enabled
                ),
                "degraded": sorted(state["degraded"]),
                "card": f"{config.PUBLIC_URL}{AGENT_CARD_WELL_KNOWN_PATH}",
            }
        },
    )
    return app
