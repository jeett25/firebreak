"""A read-only client for the Prometheus HTTP API.

Read-only is structural, not a promise: `_get` is the only way out of this module, it only ever
issues GET, and `_PATHS` is the complete set of endpoints it will call. Prometheus's admin and
delete APIs are POST-only and are not reachable from here even if a tool asked for them.
"""

from typing import Any

import httpx

from .config import PROMETHEUS_URL, REQUEST_TIMEOUT_SECONDS

# The whole surface this server uses. Anything not in here cannot be requested.
_PATHS = {
    "query": "/api/v1/query",
    "query_range": "/api/v1/query_range",
    "label_values": "/api/v1/label/__name__/values",
    "alerts": "/api/v1/alerts",
    "metadata": "/api/v1/metadata",
}


class PrometheusError(RuntimeError):
    """Prometheus answered, but with an error. The message is safe to show the agent."""


class PrometheusUnavailable(RuntimeError):
    """Prometheus could not be reached at all (usually: the `lab` profile is not running)."""


class PrometheusClient:
    """One connection pool for the process. Injected into the tools, never a module global."""

    def __init__(self, base_url: str = PROMETHEUS_URL, timeout: float = REQUEST_TIMEOUT_SECONDS):
        self.base_url = base_url
        self._http = httpx.AsyncClient(base_url=base_url, timeout=timeout)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _get(self, path_key: str, params: dict[str, Any] | None = None) -> Any:
        path = _PATHS[path_key]
        try:
            response = await self._http.get(path, params=params)
        except httpx.HTTPError as exc:
            raise PrometheusUnavailable(
                f"could not reach Prometheus at {self.base_url}: {type(exc).__name__}. "
                "The observability lab may not be running."
            ) from exc

        # Prometheus returns 400/422 with a JSON error body for a bad expression. That is useful
        # feedback for the agent, so it is read rather than raised as a transport failure.
        try:
            body = response.json()
        except ValueError as exc:
            raise PrometheusError(
                f"Prometheus returned HTTP {response.status_code} with a non-JSON body"
            ) from exc

        if body.get("status") != "success":
            raise PrometheusError(
                f"{body.get('errorType', 'error')}: {body.get('error', 'unknown error')}"
            )
        return body["data"]

    async def query(self, expr: str, at: float) -> dict[str, Any]:
        return await self._get("query", {"query": expr, "time": f"{at:.3f}"})

    async def query_range(self, expr: str, start: float, end: float, step: float) -> dict[str, Any]:
        return await self._get(
            "query_range",
            {"query": expr, "start": f"{start:.3f}", "end": f"{end:.3f}", "step": f"{step:g}"},
        )

    async def metric_names(self, start: float | None = None, end: float | None = None) -> list[str]:
        params: dict[str, Any] = {}
        if start is not None:
            params["start"] = f"{start:.3f}"
        if end is not None:
            params["end"] = f"{end:.3f}"
        return await self._get("label_values", params or None)

    async def alerts(self) -> list[dict[str, Any]]:
        data = await self._get("alerts")
        return data.get("alerts", [])

    async def metadata(self, metric: str) -> dict[str, Any]:
        return await self._get("metadata", {"metric": metric})

    async def reachable(self) -> bool:
        """Used by /health to report upstream state without failing liveness."""
        try:
            await self._get("alerts")
        except (PrometheusError, PrometheusUnavailable):
            return False
        return True
