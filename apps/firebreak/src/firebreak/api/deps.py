"""The process's long-lived objects, and where they are kept.

FastAPI's `app.state` is the holder, so nothing here is a module-level global that a test
would have to reach around. `services()` is the dependency every route uses, and it raises a
503 rather than an AttributeError when the service started degraded -- a route that fails
with a stack trace because Redis was down is a route that tells the caller nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, Request, status


@dataclass
class Services:
    redis: Any
    sevline: Any
    # The A2A client for the remediation service. `configured` is false when no URL is set.
    remediation: Any
    registry: Any
    runner: Any
    intake: Any
    outbox: Any
    sweeper: Any
    started_at: float
    degraded: dict[str, str]
    # Session 9. `postmortem` drafts one when Sevline says an incident is resolved; `learner`
    # indexes an accepted postmortem into the retrieval corpus. Both are None when Postgres
    # is unavailable, and the webhook handler says so rather than failing.
    postmortem: Any = None
    learner: Any = None


def services(request: Request) -> Services:
    found = getattr(request.app.state, "services", None)
    if found is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Firebreak is still starting up")
    return found
