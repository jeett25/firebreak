"""A read-only client for OpenSearch.

Read-only is structural, not a promise. `_request` is the only way out of this module and
`_ENDPOINTS` is the complete table of what it can address: four read endpoints, each pinned to one
HTTP method. There is no code path from any tool to `_doc`, `_bulk`, `_update`, `_delete_by_query`,
`_reindex`, `_close`, or any `_cluster`/`_settings` admin path, so "agents never get write access"
is checkable by reading this one file.

Two of those endpoints are POST. That is not a hole in the guarantee: in OpenSearch the method says
nothing about whether a call mutates -- `POST /index/_search` only reads, while `DELETE /index`
destroys, and `_search` is POST because the query has to travel as a JSON body. The guarantee here
is the path table, not the verb. Writes in OpenSearch live at different *paths*, and those paths
are not in the table and cannot be constructed: `_request` takes a key into the table, never a URL.
"""

from typing import Any

import httpx

from .config import (
    HEALTH_PROBE_TIMEOUT_SECONDS,
    LOG_INDEX_PATTERN,
    OPENSEARCH_URL,
    REQUEST_TIMEOUT_SECONDS,
)

# key -> (method, path template). `{index}` is filled with the configured index pattern and
# nothing else. The complete surface this server can reach.
_ENDPOINTS: dict[str, tuple[str, str]] = {
    "search": ("POST", "/{index}/_search"),
    "count": ("POST", "/{index}/_count"),
    "indices": ("GET", "/_cat/indices/{index}"),
    "mapping": ("GET", "/{index}/_mapping"),
}


class OpenSearchError(RuntimeError):
    """OpenSearch answered, but rejected the request. The message is safe to show the agent."""


class OpenSearchUnavailable(RuntimeError):
    """OpenSearch could not be reached at all (usually: the `lab` profile is not running)."""


class OpenSearchClient:
    """One connection pool for the process. Injected into the tools, never a module global."""

    def __init__(
        self,
        base_url: str = OPENSEARCH_URL,
        index_pattern: str = LOG_INDEX_PATTERN,
        timeout: float = REQUEST_TIMEOUT_SECONDS,
        health_timeout: float = HEALTH_PROBE_TIMEOUT_SECONDS,
    ):
        self.base_url = base_url
        self.index_pattern = index_pattern
        self._timeout = timeout
        self._health_timeout = health_timeout
        self._http = httpx.AsyncClient(base_url=base_url, timeout=timeout)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _request(
        self,
        endpoint: str,
        *,
        body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        timeout_override: float | None = None,
    ) -> Any:
        method, template = _ENDPOINTS[endpoint]
        path = template.format(index=self.index_pattern)
        # httpx reads a literal `timeout=None` as "wait forever", so the override is only passed
        # when there is one; otherwise the client's own timeout applies. The argument is not called
        # `timeout` because ruff's ASYNC109 reserves that name for coroutines that implement their
        # own deadline -- this one only forwards httpx's.
        override: dict[str, Any] = (
            {} if timeout_override is None else {"timeout": timeout_override}
        )
        try:
            response = await self._http.request(method, path, json=body, params=params, **override)
        except httpx.TimeoutException as exc:
            # Worth separating from the rest: "absent" and "too slow to answer" need different
            # reactions from the agent, and the first version reported both as "may not be running",
            # which is a lie an agent will repeat in a finding.
            waited = timeout_override if timeout_override is not None else self._timeout
            raise OpenSearchUnavailable(
                f"OpenSearch at {self.base_url} is reachable but did not answer within {waited:g}s "
                f"({type(exc).__name__}). Narrow the window, ask for fewer buckets or a smaller "
                "limit, and try again."
            ) from exc
        except httpx.HTTPError as exc:
            raise OpenSearchUnavailable(
                f"could not reach OpenSearch at {self.base_url}: {type(exc).__name__}. "
                "The observability lab may not be running."
            ) from exc

        # OpenSearch answers a bad query with 400 and a JSON body naming the cause. That is useful
        # feedback for the agent, so it is read and surfaced, not raised as a transport failure.
        try:
            payload = response.json()
        except ValueError as exc:
            raise OpenSearchError(
                f"OpenSearch returned HTTP {response.status_code} with a non-JSON body"
            ) from exc

        if isinstance(payload, dict) and "error" in payload:
            error = payload["error"]
            if isinstance(error, dict):
                reason = error.get("reason") or error.get("type", "unknown error")
                cause = (error.get("root_cause") or [{}])[0].get("reason")
                if cause and cause != reason:
                    reason = f"{reason} ({cause})"
            else:
                reason = str(error)
            raise OpenSearchError(f"OpenSearch rejected the query: {reason}")
        if response.status_code >= 400:
            raise OpenSearchError(f"OpenSearch returned HTTP {response.status_code}")
        return payload

    async def search(self, body: dict[str, Any]) -> dict[str, Any]:
        return await self._request("search", body=body)

    async def count(self, query: dict[str, Any]) -> int:
        payload = await self._request("count", body={"query": query})
        return int(payload.get("count", 0))

    async def indices(self, *, timeout_override: float | None = None) -> list[dict[str, Any]]:
        return await self._request(
            "indices",
            params={"format": "json", "h": "index,docs.count"},
            timeout_override=timeout_override,
        )

    async def reachable(self) -> bool:
        """Used by /health to report upstream state without failing liveness.

        Deliberately on a short leash: the compose healthcheck allows 3s, so a slow OpenSearch has
        to come back as `false` here rather than block the probe for the full request timeout and
        mark this container unhealthy. A starved upstream is not a dead server.
        """
        try:
            await self.indices(timeout_override=self._health_timeout)
        except (OpenSearchError, OpenSearchUnavailable):
            return False
        return True
