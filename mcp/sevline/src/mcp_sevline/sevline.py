"""The Sevline API client, scoped to the `agent` role by a table you can read in one screen.

The other four tool servers are read-only wrappers over telemetry, so for them "agents never get
write access" means GET-only. This one is different: it is the agent's write path into the system
of record, and the boundary is a *capability* boundary rather than a method boundary.

`_ROUTES` below is the complete set of requests this process can ever issue. Every entry names the
Sevline capability it consumes, and `_assert_within_agent_role()` checks at import that each one is
in the `agent` role's capability list -- copied verbatim from `packages/shared/src/roles.js`, which
is the single source of truth. Add a route outside the role and the container fails to start, which
is the point: the answer to "can the agent close an incident?" is one grep in one file.

Deliberately absent, because they belong to people (see ROLE_CAPABILITIES in roles.js):

    incident:transition        only a responder moves an incident's status
    incident:command           only a responder takes command
    incident:edit              only a responder edits the incident's details
    action:decide              only a responder approves or rejects a fix
    postmortem:write           only a responder writes the final postmortem
    postmortem-draft:accept    only a responder adopts the agent's draft

These are not offered as tools that would fail with a 403. A tool that exists is a tool the model
will try, and an agent that keeps being told "forbidden" burns steps and looks broken.

One capability the role *does* hold is also absent: `action:result`. Reporting what a fix actually
did is the remediation service's job over A2A, and giving the investigating agent a tool to claim
"executed, verified" would let it write execution state it never observed.
"""

import asyncio
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from .config import (
    HEALTH_PROBE_TIMEOUT_SECONDS,
    REQUEST_TIMEOUT_SECONDS,
    SEVLINE_SERVICE_TOKEN,
    SEVLINE_URL,
)

# Verbatim from ROLE_CAPABILITIES.agent in packages/shared/src/roles.js. If that table changes,
# this one has to change with it, and the assertion below is what forces the conversation.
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
    """One request this server may issue, and the capability Sevline will charge it against."""

    method: str
    path: str
    capability: str


# The whole surface. `{id}` is the only substitution, and it is URL-quoted at call time.
_ROUTES: dict[str, Route] = {
    "list_incidents": Route("GET", "/api/incidents", "incident:read"),
    "get_incident": Route("GET", "/api/incidents/{id}", "incident:read"),
    "create_incident": Route("POST", "/api/incidents", "incident:create"),
    "add_finding": Route("POST", "/api/incidents/{id}/findings", "finding:add"),
    "list_actions": Route("GET", "/api/incidents/{id}/actions", "action:read"),
    "create_action": Route("POST", "/api/incidents/{id}/actions", "action:create"),
    "get_action": Route("GET", "/api/actions/{id}", "action:read"),
    "write_postmortem_draft": Route(
        "PUT", "/api/incidents/{id}/postmortem-draft", "postmortem-draft:write"
    ),
}


def _assert_within_agent_role() -> None:
    """Fail at import, not in production, if a route outside the agent's role is ever added."""
    outside = {
        key: route.capability
        for key, route in _ROUTES.items()
        if route.capability not in AGENT_CAPABILITIES
    }
    if outside:
        raise RuntimeError(
            f"routes outside the Sevline `agent` role: {outside}. "
            "Humans own incident status, the decision on a fix and the final postmortem."
        )
    unexpected = {r.method for r in _ROUTES.values()} - {"GET", "POST", "PUT"}
    if unexpected:
        raise RuntimeError(f"unexpected HTTP methods in the route table: {unexpected}")


_assert_within_agent_role()

# "INC-3", "inc-3" or a bare "3". Agents read the key off the incident page and the timeline,
# and would otherwise have to be handed a 24-character Mongo id they have no way to know.
_KEY = re.compile(r"^\s*(?:inc[-\s]?)?(?P<number>\d{1,9})\s*$", re.I)
_OBJECT_ID = re.compile(r"^[0-9a-fA-F]{24}$")


class SevlineError(RuntimeError):
    """Sevline answered with an error. The message is written to be shown to the agent."""

    def __init__(self, status: int, code: str, message: str, details: Any = None):
        self.status = status
        self.code = code
        detail_text = ""
        if isinstance(details, list) and details:
            fields = ", ".join(
                f"{d.get('field', '?')}: {d.get('message', '')}"
                for d in details
                if isinstance(d, dict)
            )
            detail_text = f" ({fields})" if fields else ""
        super().__init__(f"Sevline refused this: {code} ({status}): {message}{detail_text}")


class SevlineUnavailable(RuntimeError):
    """Sevline could not be reached, or no service token was configured."""


class SevlineClient:
    """One connection pool for the process. Injected into the tools, never a module global."""

    def __init__(
        self,
        base_url: str = SEVLINE_URL,
        token: str = SEVLINE_SERVICE_TOKEN,
        timeout: float = REQUEST_TIMEOUT_SECONDS,
    ):
        self.base_url = base_url
        self.has_token = bool(token)
        # Memo for resolve_incident_id. INC-3 -> ObjectId is immutable for the life of the
        # incident, so caching it is safe, and it matters: without it every write addressed by
        # key costs an extra list request against an API the agent hits on every step.
        self._ids: dict[str, str] = {}
        self._http = httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout,
            # Set once here so no call site can forget it, and so the token never appears in a
            # tool argument, a log line or a prompt.
            headers={"Authorization": f"Bearer {token}"} if token else {},
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _request(
        self,
        route_key: str,
        *,
        path_id: str | None = None,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> Any:
        if not self.has_token:
            raise SevlineUnavailable(
                "no SEVLINE_SERVICE_TOKEN is configured, so this server cannot talk to Sevline. "
                "Run `make token` and restart the mcp-sevline container."
            )
        route = _ROUTES[route_key]
        path = route.path.replace("{id}", quote(path_id or "", safe="")) if path_id else route.path

        try:
            response = await self._http.request(route.method, path, params=params, json=body)
        except httpx.HTTPError as exc:
            raise SevlineUnavailable(
                f"could not reach Sevline at {self.base_url}: {type(exc).__name__}."
            ) from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise SevlineError(
                response.status_code, "NON_JSON", "Sevline returned a body that is not JSON"
            ) from exc

        # Every Sevline error has the shape { error: { code, message, details? } } -- see
        # errorHandler.js --
        # so a workflow refusal such as INCIDENT_CLOSED arrives as advice the agent can act on
        # rather than as an opaque failure.
        if response.is_error:
            error = payload.get("error", {}) if isinstance(payload, dict) else {}
            raise SevlineError(
                response.status_code,
                error.get("code", "ERROR"),
                error.get("message", "unknown error"),
                error.get("details"),
            )
        # 201 means a row was written, 200 that an idempotency key matched an existing one.
        if isinstance(payload, dict):
            payload = {**payload, "_status": response.status_code}
        return payload

    # --- reads -------------------------------------------------------------------------------

    async def list_incidents(self, **params: Any) -> dict[str, Any]:
        return await self._request("list_incidents", params=params or None)

    async def get_incident(self, incident_id: str) -> dict[str, Any]:
        return await self._request("get_incident", path_id=incident_id)

    async def list_actions(self, incident_id: str) -> dict[str, Any]:
        return await self._request("list_actions", path_id=incident_id)

    async def get_action(self, action_id: str) -> dict[str, Any]:
        return await self._request("get_action", path_id=action_id)

    # --- writes ------------------------------------------------------------------------------

    async def create_incident(self, body: dict[str, Any]) -> dict[str, Any]:
        return await self._request("create_incident", body=body)

    async def add_finding(self, incident_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return await self._request("add_finding", path_id=incident_id, body=body)

    async def create_action(self, incident_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return await self._request("create_action", path_id=incident_id, body=body)

    async def write_postmortem_draft(
        self, incident_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        return await self._request("write_postmortem_draft", path_id=incident_id, body=body)

    # --- helpers -----------------------------------------------------------------------------

    async def resolve_incident_id(self, ref: str) -> str:
        """Turn "INC-3", "3" or a raw Mongo id into the id the API's routes take.

        Sevline's routes are keyed by ObjectId, but every human-facing surface -- the incident
        page, the timeline, an alert -- says INC-3. Without this an agent either guesses a 24-hex
        string or has to list incidents by hand before every write.
        """
        text = (ref or "").strip()
        if _OBJECT_ID.match(text):
            return text
        if cached := self._ids.get(text.upper()):
            return cached
        if match := _KEY.match(text):
            number = int(match["number"])
            # `q` matches the incident number exactly as well as the title, so one page is enough.
            page = await self.list_incidents(q=str(number), limit=50)
            for item in page.get("items", []):
                if item.get("number") == number:
                    resolved = str(item.get("id"))
                    self._ids[text.upper()] = resolved
                    return resolved
            raise SevlineError(404, "NOT_FOUND", f"there is no incident INC-{number}")
        raise SevlineError(
            400,
            "INVALID_ID",
            f"could not read {ref!r} as an incident. Use its key (e.g. 'INC-3') or its id.",
        )

    async def reachable(self, budget: float = HEALTH_PROBE_TIMEOUT_SECONDS) -> bool:
        """Used by /health. Bounded by its own short budget, never the request timeout: a probe
        that outlasts the healthcheck turns a slow upstream into a false unhealthy container."""
        try:
            async with asyncio.timeout(budget):
                await self.list_incidents(limit=1)
        except (SevlineError, SevlineUnavailable, TimeoutError):
            return False
        return True
