"""`GET /health`.

Liveness, plus what each dependency looked like the last time it was touched. Two rules,
both learned in Session 5 when a health probe that made an upstream request got a perfectly
healthy MCP server marked unhealthy under load:

* **The probe is cheap and has its own leash.** Each check gets a 2-second budget, and the
  whole endpoint answers within the container healthcheck's budget even when everything is
  slow.
* **A degraded dependency is still a 200.** `depends_on: service_healthy` means an unhealthy
  Firebreak blocks nothing but itself -- but a restart loop during an incident helps nobody,
  and Sevline being down is a thing Firebreak is *designed* to survive. The body says what is
  wrong; the status code says the process is alive.
"""

from __future__ import annotations

import asyncio
import time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from firebreak import config, evals
from firebreak.agents import models
from firebreak.db import pool, repo
from firebreak.events import bus
from firebreak.graph.graph import checkpointer_if_open
from firebreak.rag import store
from firebreak.telemetry import tracing

from .deps import Services, services

router = APIRouter()

Svc = Annotated[Services, Depends(services)]


def _tape(svc: Any) -> Any:
    """This process's cassette, when it has one. `svc` is the running services, not the
    `services` dependency function -- naming the parameter `services` here shadowed it and
    read the tape off a function object, which is always None and always silently wrong."""
    return getattr(getattr(svc, "registry", None), "tape", None)


@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    """Never raises. A health endpoint that can fail is one more thing to debug."""
    svc: Services | None = getattr(request.app.state, "services", None)
    postgres, redis_ok = await asyncio.gather(pool.reachable(), bus.reachable())

    body: dict[str, Any] = {
        "status": "ok" if postgres and redis_ok else "degraded",
        "postgres_reachable": postgres,
        "redis_reachable": redis_ok,
        "checkpointer": checkpointer_if_open() is not None,
        "provider": config.LLM_PROVIDER,
        # `mode` and `graph_variant` are what tell a reader of this body whether the deployment
        # they are looking at can act at all. A replay host answers everything else identically
        # to a live one.
        "mode": config.DEMO_MODE,
        "graph_variant": config.GRAPH_VARIANT,
        # Present only when a cassette is in play, so an ordinary deployment's body is
        # unchanged and an eval run says plainly that its tools were not live.
        **({"cassette": _tape(svc).summary()} if _tape(svc) else {}),
        "models": {
            "commander": config.COMMANDER_MODEL,
            "specialist": config.SPECIALIST_MODEL,
            "postmortem": config.POSTMORTEM_MODEL,
            "baseline": config.BASELINE_MODEL,
            "key_configured": bool(config.GROQ_API_KEY),
            # Which providers have a key. A `google:` entry in the chain is useless without
            # one, and the failure would otherwise only show up at the moment the fallback is
            # needed -- which is the worst moment to discover it.
            "providers": {
                "groq": bool(config.GROQ_API_KEY),
                "google": bool(config.GOOGLE_API_KEY),
            },
            "unusable_fallbacks": [
                name
                for name in config.LLM_FALLBACK_MODELS
                if models.split_provider(name)[0] == "google" and not config.GOOGLE_API_KEY
            ],
            # The chain a role falls back along when a model's daily allowance is gone, and
            # which models are currently out. Worth surfacing: a deployment quietly running
            # on its third-choice model is answering questions differently from one that is
            # not, and nothing else on this page would say so.
            "fallbacks": config.LLM_FALLBACK_MODELS,
            **({"spent": spent} if (spent := models.spent_models()) else {}),
        },
        "tracing": tracing.enabled(),
    }

    if svc is not None:
        body["uptime_seconds"] = round(time.monotonic() - svc.started_at, 1)
        body["degraded"] = svc.degraded
        body["mcp"] = svc.registry.summary() if svc.registry else {}
        body["specialists"] = svc.runner.specialists() if svc.runner else []
        body["runs_in_flight"] = svc.runner.in_flight if svc.runner else []
        body["runs_waiting"] = svc.runner.waiting if svc.runner else []
        body["intake"] = svc.intake is not None
        # Visible because an allow-list that is set and forgotten looks exactly like an alert
        # pipeline that has stopped working.
        if config.INTAKE_SERVICE_ALLOWLIST:
            body["intake_service_allowlist"] = sorted(config.INTAKE_SERVICE_ALLOWLIST)
        body["outbox_worker"] = svc.outbox is not None
        body["approval_sweeper"] = svc.sweeper is not None
        # Resolves the agent card, so this reports what the remediation service *says* it can
        # do rather than only that a port is open. A card with three skills instead of four
        # would mean the two sides have drifted, which is worth seeing here rather than when
        # an action is approved.
        body["remediation"] = (
            await svc.remediation.probe()
            if svc.remediation is not None
            else {"reachable": False, "reason": "no client"}
        )
    else:
        body["status"] = "starting"

    if postgres:
        try:
            body["outbox"] = await repo.outbox_depth()
        except Exception:
            body["outbox"] = {}
        # An empty corpus is the quiet failure worth surfacing: retrieval returns nothing, the
        # knowledge specialist reports an honest nothing, and the run looks merely unlucky rather
        # than misconfigured.
        try:
            body["corpus"] = await store.stats()
        except Exception:
            body["corpus"] = {}
        # How many recorded runs this deployment can serve. On the demo host this is the only
        # number that decides whether the Replays page has anything on it.
        try:
            body["replays"] = await repo.replay_count()
            body["evalReports"] = evals.count()
        except Exception:
            body["replays"] = 0
    return body
