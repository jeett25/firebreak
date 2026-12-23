"""A read-only client for the Jaeger query API.

Read-only is structural, not a promise: `_get` is the only way out of this module, it only ever
issues GET, and `_PATHS` is the complete set of endpoints it will call. Jaeger has no write API
reachable over HTTP at all, but the same discipline is kept so the guarantee is checkable by
reading one file in every one of these servers.

Two facts about Jaeger 2.x that this module exists to hide from the tools:

1. **Only the v3 API exists.** `/api/traces` and friends are gone (404). The v3 paths are
   `/api/v3/traces`, `/api/v3/services`, `/api/v3/operations`, and every query parameter is
   prefixed `query.`. The one exception is `/api/dependencies`, which is still the old v1 shape
   and still works.
2. **`/api/v3/traces` is a gRPC-gateway *streaming* endpoint.** Its body is one or more
   newline-separated `{"result": ...}` JSON objects, one per batch, not necessarily a single JSON
   document. Jaeger 2.23.0 happens to emit one chunk even for a 12 MB answer, but the contract
   allows several and a future version may use it, so `_parse_stream` merges them. Parsing the
   body with a plain `json.loads` would silently drop every trace after the first chunk.
"""

import json
from typing import Any

import httpx

from .config import HEALTH_PROBE_TIMEOUT_SECONDS, JAEGER_URL, REQUEST_TIMEOUT_SECONDS

# The whole surface this server uses. Anything not in here cannot be requested.
_PATHS = {
    "traces": "/api/v3/traces",
    "trace": "/api/v3/traces/{trace_id}",
    "services": "/api/v3/services",
    "operations": "/api/v3/operations",
    "dependencies": "/api/dependencies",
}


class JaegerError(RuntimeError):
    """Jaeger answered, but with an error. The message is safe to show the agent."""


class JaegerUnavailable(RuntimeError):
    """Jaeger could not be reached at all (usually: the `lab` profile is not running)."""


class JaegerClient:
    """One connection pool for the process. Injected into the tools, never a module global."""

    def __init__(self, base_url: str = JAEGER_URL, timeout: float = REQUEST_TIMEOUT_SECONDS):
        self.base_url = base_url
        self._http = httpx.AsyncClient(base_url=base_url, timeout=timeout)
        # How the last request to Jaeger went, so /health can report upstream state without
        # making a request of its own. None until something has talked to Jaeger at all.
        self.last_upstream_ok: bool | None = None

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _get(
        self,
        path_key: str,
        params: dict[str, Any] | None = None,
        *,
        path_args: dict[str, str] | None = None,
        empty_on_404: bool = False,
        timeout_seconds: float | None = None,
    ) -> tuple[Any, int]:
        """Return (decoded body, raw byte count). The byte count is reported to the agent so the
        saving from summarising is visible rather than claimed."""
        path = _PATHS[path_key].format(**(path_args or {}))
        try:
            if timeout_seconds is None:
                response = await self._http.get(path, params=params)
            else:
                response = await self._http.get(path, params=params, timeout=timeout_seconds)
        except httpx.HTTPError as exc:
            self.last_upstream_ok = False
            raise JaegerUnavailable(
                f"could not reach Jaeger at {self.base_url}: {type(exc).__name__}. "
                "The observability lab may not be running."
            ) from exc
        self.last_upstream_ok = True  # it answered; a 4xx is still a working Jaeger

        raw = response.content
        # Jaeger says "no traces found" with a 404 and a JSON error body. For a search that is a
        # legitimate empty answer, not a failure, so the caller chooses which it is.
        if response.status_code == 404 and empty_on_404:
            return None, len(raw)

        if response.status_code >= 400:
            raise JaegerError(_error_message(raw, response.status_code))

        try:
            return _parse_stream(raw), len(raw)
        except ValueError as exc:
            raise JaegerError(
                f"Jaeger returned HTTP {response.status_code} with a body this server could not "
                f"read as JSON: {exc}"
            ) from exc

    async def search_traces(self, params: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
        """Return (resourceSpans, raw bytes). `params` are already `query.`-prefixed."""
        body, size = await self._get("traces", params, empty_on_404=True)
        return _resource_spans(body), size

    async def get_trace(self, trace_id: str) -> tuple[list[dict[str, Any]], int]:
        body, size = await self._get(
            "trace", path_args={"trace_id": trace_id}, empty_on_404=True
        )
        return _resource_spans(body), size

    async def services(self) -> list[str]:
        body, _ = await self._get("services")
        return list(body.get("services") or [])

    async def operations(self, service: str) -> list[dict[str, Any]]:
        body, _ = await self._get("operations", {"service": service})
        return list(body.get("operations") or [])

    async def dependencies(self, end_millis: int, lookback_millis: int) -> list[dict[str, Any]]:
        body, _ = await self._get(
            "dependencies", {"endTs": end_millis, "lookback": lookback_millis}
        )
        return list(body.get("data") or [])

    async def probe(self) -> bool:
        """Ask Jaeger whether it is there, on a short budget. Only `/health?probe=1` calls this.

        /health does NOT call it by default, and that is deliberate. The compose healthcheck
        allows the whole request three seconds, and Jaeger under load takes longer than that to
        answer even a 1 KB query -- measured 40 s on this machine. A liveness check that waits on
        an upstream turns a slow Jaeger into an unhealthy MCP container, which then blocks every
        service that waits on it. `last_upstream_ok` carries the same information for free.
        """
        try:
            await self._get("services", timeout_seconds=HEALTH_PROBE_TIMEOUT_SECONDS)
        except (JaegerError, JaegerUnavailable):
            return False
        return True


def _error_message(raw: bytes, status: int) -> str:
    """Jaeger's errors are `{"error": {"httpCode": 400, "message": "..."}}`, and the message is
    genuinely useful to the agent -- "min start time must be before max start time" tells it what
    to fix. Fall back to the status when the body is not that shape."""
    try:
        body = json.loads(raw)
    except ValueError:
        return f"Jaeger returned HTTP {status}"
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict) and error.get("message"):
        return f"Jaeger: {error['message']} (HTTP {error.get('httpCode', status)})"
    return f"Jaeger returned HTTP {status}"


def _parse_stream(raw: bytes) -> Any:
    """Decode one or more newline-separated JSON objects into a single merged object.

    The gateway sends `{"result": {...}}\\n{"result": {...}}` for a streamed answer. Merging means
    concatenating the `resourceSpans` of every chunk; for the non-streaming endpoints there is one
    chunk and this is just `json.loads`.
    """
    text = raw.decode("utf-8", errors="replace").strip()
    if not text:
        return {}
    chunks = [json.loads(line) for line in text.splitlines() if line.strip()]
    if len(chunks) == 1:
        return chunks[0]
    merged: dict[str, Any] = {"result": {"resourceSpans": []}}
    for chunk in chunks:
        merged["result"]["resourceSpans"].extend(_resource_spans(chunk))
    return merged


def _resource_spans(body: Any) -> list[dict[str, Any]]:
    """`{"result": {"resourceSpans": [...]}}` -> the list, or [] for an empty/404 answer."""
    if not isinstance(body, dict):
        return []
    result = body.get("result") or body
    if not isinstance(result, dict):
        return []
    return list(result.get("resourceSpans") or [])
