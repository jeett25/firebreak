"""This service's own client for Sevline, and the approval check that is the point of it.

The whole reason the remediation service talks to Sevline at all is that it must not take
Firebreak's word for an approval. Firebreak says "this action is approved"; this asks the
system of record, with its own credential, and compares three things:

1. the action's `status` is `approved` (for tier 2) or `auto_approved` (for tier 0 and 1);
2. its `idempotencyKey` matches the one in the request, so an approval for one action cannot
   be replayed to authorise another;
3. its `actionType` and `params` match what is about to be run, so an approved
   `disable_flag(paymentFailure)` cannot become a `disable_flag(emitRawPii)` in transit.

Any one of those failing is a refusal with the mismatch named. The route table and the
capability assertion mirror `apps/firebreak/src/firebreak/sevline.py` for the same reason it
does: "what can this process do to the record?" should be one grep in one file. This process
can read an action and report a result. It cannot create one, decide one, or touch an
incident.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from . import config
from .models import ActionRef, Check

logger = logging.getLogger(__name__)

# From ROLE_CAPABILITIES.agent in packages/shared/src/roles.js. This service uses a narrow
# slice of it: two capabilities, both about actions.
USED_CAPABILITIES = frozenset({"action:read", "action:result"})


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    capability: str


_ROUTES: dict[str, Route] = {
    "get_action": Route("GET", "/api/actions/{id}", "action:read"),
    "report_result": Route("POST", "/api/actions/{id}/result", "action:result"),
}

_outside = {k: r.capability for k, r in _ROUTES.items() if r.capability not in USED_CAPABILITIES}
if _outside:
    raise RuntimeError(f"routes outside this service's declared capabilities: {_outside}")

# What Sevline's state machine calls an action that may run. Tier 1 and below never reaches
# `approved`, because no person is asked; it starts at `auto_approved`.
READY_STATUSES = frozenset({"approved", "auto_approved"})


class SevlineUnavailable(RuntimeError):
    """Could not reach Sevline, or no token is configured.

    This is a refusal, not a retry. An action whose approval cannot be confirmed is an action
    that does not run -- the failure mode of guessing here is executing something nobody
    approved, which is the one outcome the whole design exists to prevent.
    """


class SevlineError(RuntimeError):
    def __init__(self, status: int, code: str, message: str) -> None:
        self.status = status
        self.code = code
        super().__init__(f"{code} ({status}): {message}")


class SevlineClient:
    def __init__(
        self,
        base_url: str = config.SEVLINE_URL,
        token: str = config.SEVLINE_SERVICE_TOKEN,
        timeout: float = config.SEVLINE_TIMEOUT_SECONDS,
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
        self, key: str, *, path_id: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if not self.has_token:
            raise SevlineUnavailable(
                "no SEVLINE_SERVICE_TOKEN is configured for remediation, so it cannot confirm "
                "that anything was approved. Issue one with `make token ARGS=--name=remediation`."
            )
        route = _ROUTES[key]
        path = route.path.replace("{id}", quote(path_id, safe=""))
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
        return payload if isinstance(payload, dict) else {}

    async def get_action(self, action_id: str) -> dict[str, Any]:
        payload = await self._request("get_action", path_id=action_id)
        action = payload.get("action", payload)
        return action if isinstance(action, dict) else {}

    async def report_result(
        self, action_id: str, status: str, details: dict[str, Any]
    ) -> dict[str, Any]:
        """Tell Sevline what happened. Best-effort by design: the effect has already landed,
        so a reporting failure must not look like an execution failure. The caller logs it
        and carries the detail back over A2A instead, where the run records it."""
        payload = await self._request(
            "report_result", path_id=action_id, body={"status": status, "details": details}
        )
        action = payload.get("action", payload)
        return action if isinstance(action, dict) else {}

    async def reachable(self, budget: float = 2.0) -> bool:
        try:
            response = await self._http.get("/api/health", timeout=budget)
            return response.status_code < 500
        except httpx.HTTPError:
            return False


def approval_check(
    *, action: dict[str, Any], request_action: ActionRef, tier: int, needs_human: bool
) -> Check:
    """Compare Sevline's record against what is about to be run. A pure function, so the
    rule can be read without a running Sevline."""
    status = str(action.get("status", ""))
    recorded_key = str(action.get("idempotencyKey", ""))
    recorded_type = str(action.get("actionType", ""))
    recorded_params = action.get("params") or {}

    if status not in READY_STATUSES:
        return Check(
            name="approval",
            passed=False,
            detail=(
                f"Sevline records this action as {status!r}, not approved. Nothing ran."
                if status
                else "Sevline has no status for this action. Nothing ran."
            ),
        )
    if needs_human and status != "approved":
        return Check(
            name="approval",
            passed=False,
            detail=(
                f"this is a tier {tier} action, which needs a person, but Sevline records it "
                f"as {status!r} -- approved by policy rather than by a responder. Nothing ran."
            ),
        )
    if request_action.idempotency_key and recorded_key != request_action.idempotency_key:
        return Check(
            name="approval",
            passed=False,
            detail=(
                "the approved action is not this one: Sevline's idempotency key is "
                f"{recorded_key!r} and the request's is {request_action.idempotency_key!r}."
            ),
        )
    if recorded_type and recorded_type != request_action.action_type:
        return Check(
            name="approval",
            passed=False,
            detail=(
                f"Sevline approved {recorded_type!r} and the request asks for "
                f"{request_action.action_type!r}."
            ),
        )
    # Compared as strings: Sevline stores params as JSON, where a replica count may be a
    # number, while the request carries the catalog's string form.
    wanted = {k: str(v) for k, v in request_action.params.items()}
    recorded = {k: str(v) for k, v in recorded_params.items() if str(v).strip()}
    if recorded and recorded != wanted:
        return Check(
            name="approval",
            passed=False,
            detail=(
                f"the approved parameters are {recorded} and the request carries {wanted}."
            ),
        )

    who = action.get("decidedBy") or {}
    name = who.get("name") if isinstance(who, dict) else None
    return Check(
        name="approval",
        passed=True,
        detail=(
            f"Sevline records this action as {status}"
            + (f", decided by {name}" if name else ", approved by policy")
        ),
    )
