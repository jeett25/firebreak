"""Firebreak's client for the Sevline API.

`mcp/sevline` wraps the same API as *tools for a model*. This is the client used by code
that is not a model: intake, which opens the incident, and the outbox worker, which
delivers findings and notes. The two exist separately on purpose, and the whole difference
is the outbox. Giving the graph a write tool would let an agent write to Sevline directly,
which works until Sevline is down -- at which point the run loses its findings instead of
queueing them. So the agents hold no write path, and every write in this file is reached
only from a queued outbox row or from intake.

The route table and the capability assertion are the same pattern as mcp-sevline's, for
the same reason: the answer to "what can this process do to the record?" should be one
grep in one file.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from firebreak import config

logger = logging.getLogger(__name__)

# Verbatim from ROLE_CAPABILITIES.agent in packages/shared/src/roles.js, as in
# mcp/sevline/src/mcp_sevline/sevline.py. Session 11 owes a test that reads the JS.
AGENT_CAPABILITIES = frozenset(
    {
        "incident:create",
        "incident:read",
        "note:add",
        "finding:add",
        "action:read",
        "action:create",
        "action:result",
        "postmortem-draft:write",
    }
)


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    capability: str


_ROUTES: dict[str, Route] = {
    "create_incident": Route("POST", "/api/incidents", "incident:create"),
    "add_finding": Route("POST", "/api/incidents/{id}/findings", "finding:add"),
    "add_note": Route("POST", "/api/incidents/{id}/notes", "note:add"),
    "get_incident": Route("GET", "/api/incidents/{id}", "incident:read"),
    # Session 9. The draft the Postmortem agent writes. A draft is not a postmortem: Sevline
    # keeps it in its own field, it never satisfies the SEV1/SEV2 close rule, and a responder
    # has to accept it and save it under their own name before it becomes the record.
    "write_postmortem_draft": Route(
        "PUT", "/api/incidents/{id}/postmortem-draft", "postmortem-draft:write"
    ),
    # Session 8. The ActionRequest is the only Sevline write the graph makes synchronously
    # rather than through the outbox, and the reason is the id: an approval card a responder
    # can answer does not exist until Sevline has minted one, and the graph cannot pause on
    # a decision about an action nobody can see. A queued create would pause the run on an
    # id it does not have. So this one write is allowed to fail the node instead, and the
    # node escalates -- which is the honest outcome, since there is no human path either.
    "create_action": Route("POST", "/api/incidents/{id}/actions", "action:create"),
    "get_action": Route("GET", "/api/actions/{id}", "action:read"),
    # Only ever used for one status: `expired`. Every other result -- executing, executed,
    # verified, undone, failed -- is reported by the remediation service with its own
    # credential, which is what keeps the record of what happened independent of the agent
    # that asked for it. An expiry has no executor to report it: nothing ran, and the only
    # party that knows the question went stale is the one that asked it.
    "report_result": Route("POST", "/api/actions/{id}/result", "action:result"),
}

_outside = {k: r.capability for k, r in _ROUTES.items() if r.capability not in AGENT_CAPABILITIES}
if _outside:
    raise RuntimeError(f"routes outside the Sevline 'agent' role: {_outside}")


class SevlineError(RuntimeError):
    """Sevline refused the write. `retryable` decides whether the outbox tries again: a
    validation error will be refused identically for ever, so retrying it is a loop."""

    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.code = code
        super().__init__(f"{code} ({status}): {message}")

    @property
    def retryable(self) -> bool:
        return self.status >= 500 or self.status == 429


class SevlineUnavailable(RuntimeError):
    """Could not reach Sevline, or no token is configured. Always retryable."""


class SevlineClient:
    def __init__(
        self,
        base_url: str = config.SEVLINE_URL,
        token: str = config.SEVLINE_SERVICE_TOKEN,
        timeout: float = 15.0,
    ) -> None:
        self.base_url = base_url
        self.has_token = bool(token)
        self._http = httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout,
            headers={"Authorization": f"Bearer {token}"} if token else {},
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _request(
        self, route_key: str, *, path_id: str | None = None, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if not self.has_token:
            raise SevlineUnavailable(
                "no SEVLINE_SERVICE_TOKEN is configured; run `make token` and restart firebreak"
            )
        route = _ROUTES[route_key]
        path = route.path.replace("{id}", quote(path_id or "", safe="")) if path_id else route.path
        try:
            response = await self._http.request(route.method, path, json=body)
        except httpx.HTTPError as exc:
            raise SevlineUnavailable(
                f"could not reach Sevline at {self.base_url}: {type(exc).__name__}"
            ) from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise SevlineError(response.status_code, "NON_JSON", "body was not JSON") from exc
        if response.is_error:
            error = payload.get("error", {}) if isinstance(payload, dict) else {}
            raise SevlineError(
                response.status_code,
                error.get("code", "ERROR"),
                error.get("message", "unknown error"),
            )
        return {**payload, "_status": response.status_code} if isinstance(payload, dict) else {}

    async def create_incident(
        self,
        *,
        title: str,
        severity: str,
        services: list[str],
        description: str = "",
        alert_fingerprint: str | None = None,
    ) -> dict[str, Any]:
        """Idempotent on `alertFingerprint`: the same alert twice returns the open incident
        rather than opening a second one (Sevline enforces this with a partial unique index)."""
        body: dict[str, Any] = {
            "title": title,
            "severity": severity,
            "services": services,
            "description": description,
            # Fixed, never an argument: claiming `source: "human"` would forge provenance.
            "source": "firebreak",
        }
        if alert_fingerprint:
            body["alertFingerprint"] = alert_fingerprint
        return await self._request("create_incident", body=body)

    async def add_finding(self, incident_id: str, finding: dict[str, Any]) -> dict[str, Any]:
        return await self._request("add_finding", path_id=incident_id, body=finding)

    async def add_note(self, incident_id: str, body: str) -> dict[str, Any]:
        return await self._request("add_note", path_id=incident_id, body={"body": body})

    async def create_action(self, incident_id: str, action: dict[str, Any]) -> dict[str, Any]:
        """Propose a fix. Idempotent on `idempotencyKey`, which is derived from the run and
        the proposal, so a resumed node asks the same question rather than a second one."""
        return await self._request("create_action", path_id=incident_id, body=action)

    async def expire_action(self, action_id: str, reason: str) -> dict[str, Any]:
        """Mark a proposal nobody answered as expired. See the route table above."""
        return await self._request(
            "report_result",
            path_id=action_id,
            body={"status": "expired", "details": {"reason": reason[:1000], "by": "firebreak"}},
        )

    async def get_incident(self, incident_id: str) -> dict[str, Any]:
        """The incident and its whole timeline, as Sevline answers it: `{incident, timeline}`.

        The timeline is what a postmortem is written from -- including the part no agent
        produced, which is usually the part that says how it was actually fixed.
        """
        return await self._request("get_incident", path_id=incident_id)

    async def write_postmortem_draft(
        self, incident_id: str, draft: dict[str, Any]
    ) -> dict[str, Any]:
        """Store Firebreak's draft. Delivered through the outbox like any other write."""
        return await self._request("write_postmortem_draft", path_id=incident_id, body=draft)

    async def get_action(self, action_id: str) -> dict[str, Any]:
        """Read an ActionRequest back. Used to confirm the state a webhook claims, since a
        webhook body is an assertion and the record is the fact."""
        return await self._request("get_action", path_id=action_id)

    async def reachable(self, budget: float = 2.0) -> bool:
        try:
            async with asyncio.timeout(budget):
                response = await self._http.get("/api/health")
                return response.status_code < 500
        except Exception:
            return False
