"""The MCP surface: four read-only tools over Prometheus.

The docstring of each tool is what the model reads when it decides whether to call it, and the type
hints are the JSON Schema the SDK validates arguments against. Both are therefore written for the
model, not for us: they name the lab's real metrics and push towards relative times.
"""

import contextlib
from collections.abc import AsyncIterator
from typing import Annotated, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.requests import Request
from starlette.responses import JSONResponse

from .config import MAX_EXPR_LENGTH, PROMETHEUS_URL
from .models import AlertsResult, InstantQueryResult, MetricListResult, RangeQueryResult
from .prom import PrometheusClient, PrometheusError, PrometheusUnavailable
from .summarize import (
    summarize_alerts,
    summarize_instant,
    summarize_metric_names,
    summarize_range,
)
from .timeparse import TimeParseError, parse_duration, parse_time, to_iso

# Written into the MCP handshake. The agent sees it once, before any tool call, which is a cheaper
# place to put the lab's metric names than repeating them in four tool descriptions.
INSTRUCTIONS = """\
Read-only access to the Prometheus instance watching the demo shop. Nothing here can change the
target system.

Service health in this deployment comes from span metrics, not from the services' own counters:
  traces_span_metrics_calls_total{service_name, span_kind, status_code}
  traces_span_metrics_duration_milliseconds_bucket{service_name, span_kind, le}
Use span_kind="SPAN_KIND_SERVER" for inbound requests and status_code="STATUS_CODE_ERROR" for
failures. Two recording rules are precomputed and are cheaper than writing the ratio by hand:
  service:request_errors:ratio_rate2m   error ratio, 0 to 1, by service_name
  service:request_duration_ms:p95_2m    p95 latency in ms, by service_name

Scrapes are every 60 seconds, so windows under about 3 minutes can be empty even when the service
is broken. Prefer windows of 15 minutes or more.

Times accept 'now', a relative value such as 'now-15m', Unix seconds or ISO-8601. Prefer the
relative form. Results are capped and summarised; always read the `truncated` flag and `note`.
"""

_EXPR = Annotated[
    str,
    Field(description="A PromQL expression.", max_length=MAX_EXPR_LENGTH),
]
_MAX_SERIES = Annotated[
    int, Field(10, ge=1, le=50, description="Most series to return. Raise only if truncated.")
]
_READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=True)

# Prometheus refuses more than 11,000 points per series; stay well under it.
MAX_RANGE_POINTS = 1000


def _fail(exc: Exception) -> ToolError:
    """Every failure reaches the agent as tool text it can act on, not a dead graph node."""
    return ToolError(str(exc))


def build_server(client: PrometheusClient) -> MCPServer:
    """Build the server around an injected client, so a test can pass a fake one."""

    @contextlib.asynccontextmanager
    async def lifespan(_: MCPServer) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await client.aclose()

    mcp = MCPServer(
        name="mcp-prometheus",
        title="Prometheus (read-only)",
        version="0.1.0",
        instructions=INSTRUCTIONS,
        lifespan=lifespan,
    )

    @mcp.tool(title="Run a PromQL query at one instant", annotations=_READ_ONLY)
    async def query(
        expr: _EXPR,
        at: Annotated[
            str, Field("now", description="The instant to evaluate at, e.g. 'now' or 'now-5m'.")
        ] = "now",
        max_series: _MAX_SERIES = 10,
    ) -> InstantQueryResult:
        """Evaluate a PromQL expression at a single point in time.

        Use this for a current value: "what is the error ratio for payment right now". For how a
        value moved over a window, use query_range instead.
        """
        try:
            instant = parse_time(at)
            data = await client.query(expr, instant)
        except (TimeParseError, PrometheusError, PrometheusUnavailable) as exc:
            raise _fail(exc) from exc
        return summarize_instant(data, expr=expr, at=instant, max_series=max_series)

    @mcp.tool(title="Run a PromQL query over a window", annotations=_READ_ONLY)
    async def query_range(
        expr: _EXPR,
        start: Annotated[str, Field("now-30m", description="Start of the window.")] = "now-30m",
        end: Annotated[str, Field("now", description="End of the window.")] = "now",
        step: Annotated[
            # A number as well as a string, because models write `step: 60` as often as
            # `step: "60s"` and Groq rejects the *whole* tool call when the schema says
            # string-or-null -- a deterministic 400 that the caller then retries six times
            # for nothing. `parse_duration` has always accepted both; only the schema
            # disagreed.
            str | float | None,
            Field(
                None,
                description="Resolution: '60s', or a bare number of seconds. "
                "Left empty, it is chosen for you.",
            ),
        ] = None,
        max_series: _MAX_SERIES = 10,
        max_points: Annotated[
            int, Field(12, ge=3, le=60, description="Sample points returned per series.")
        ] = 12,
    ) -> RangeQueryResult:
        """Evaluate a PromQL expression over a time window and summarise each series.

        Returns the shape of each series (min, max, average, first, last, where the peak was,
        which way it is moving) plus evenly spaced sample points -- NOT every point. This is how
        you establish when something started and whether it is still getting worse.
        """
        try:
            start_at = parse_time(start)
            end_at = parse_time(end)
            if end_at <= start_at:
                raise ToolError(f"end ({end}) must be after start ({start}).")
            span = end_at - start_at
            # Default to roughly 60 points, never finer than the 60s scrape interval.
            step_seconds = parse_duration(step, field="step") if step else max(60.0, span / 60)
            if span / step_seconds > MAX_RANGE_POINTS:
                step_seconds = span / MAX_RANGE_POINTS
            data = await client.query_range(expr, start_at, end_at, step_seconds)
        except (TimeParseError, PrometheusError, PrometheusUnavailable) as exc:
            raise _fail(exc) from exc
        return summarize_range(
            data,
            expr=expr,
            start=start_at,
            end=end_at,
            step=round(step_seconds, 3),
            max_series=max_series,
            max_points=max_points,
        )

    @mcp.tool(title="List metric names", annotations=_READ_ONLY)
    async def list_metrics(
        pattern: Annotated[
            str | None,
            Field(None, description="Case-insensitive substring, e.g. 'span_metrics' or 'cart'."),
        ] = None,
        limit: Annotated[int, Field(50, ge=1, le=200, description="Most names to return.")] = 50,
    ) -> MetricListResult:
        """List the metric names Prometheus knows, optionally filtered by substring.

        Call this before guessing a metric name. With no pattern it returns the first names
        alphabetically, which is rarely what you want -- pass a pattern.
        """
        try:
            names = await client.metric_names()
        except (PrometheusError, PrometheusUnavailable) as exc:
            raise _fail(exc) from exc
        return summarize_metric_names(names, pattern=pattern, limit=limit)

    @mcp.tool(title="List active alerts", annotations=_READ_ONLY)
    async def alerts(
        state: Annotated[
            Literal["firing", "pending"] | None,
            Field(None, description="Leave empty for both."),
        ] = None,
        limit: Annotated[int, Field(20, ge=1, le=100)] = 20,
    ) -> AlertsResult:
        """List the alerts that are currently firing or pending, newest first.

        Alerts describe symptoms only ("payment is failing requests"), never causes. Use this to
        see whether anything else broke at the same time, which is often the real lead.
        """
        try:
            raw = await client.alerts()
        except (PrometheusError, PrometheusUnavailable) as exc:
            raise _fail(exc) from exc
        return summarize_alerts(raw, state=state, limit=limit, now=parse_time("now"))

    @mcp.custom_route("/health", methods=["GET"])
    async def health(request: Request) -> JSONResponse:
        """Liveness, plus upstream state as information -- but with NO upstream request of its own.

        Prometheus lives in the `lab` compose profile, so it is legitimately absent most of the
        time; if this returned unhealthy then, `make up` would never finish. It also must not WAIT
        on Prometheus: compose allows this whole request 3 seconds, and a loaded Prometheus has
        taken far longer, which marks the container unhealthy while it is answering tool calls
        perfectly well. Since `firebreak` has `depends_on: service_healthy` on this server, that
        false unhealthy would block the whole stack. So the normal path reports what the last real
        tool call saw, and only `GET /health?probe=1` actually asks Prometheus.
        """
        body: dict[str, object] = {"status": "ok", "prometheus_url": PROMETHEUS_URL}
        if request.query_params.get("probe"):
            body["prometheus_reachable"] = await client.reachable()
            body["checked"] = "now"
        else:
            body["prometheus_reachable"] = client.last_upstream_ok
            body["checked"] = (
                to_iso(client.last_upstream_at) if client.last_upstream_at else "never"
            )
        return JSONResponse(body)

    return mcp


def create_server() -> MCPServer:
    return build_server(PrometheusClient())


def transport_security(host: str, port: int) -> TransportSecuritySettings:
    """Host-header allowlist.

    The SDK only turns DNS-rebinding protection on by itself when bound to localhost. We bind
    0.0.0.0 so other containers can reach us, which would silently leave it off, so the allowlist
    is set explicitly: the compose service name, and localhost for the debugging port mapping.
    """
    return TransportSecuritySettings(
        allowed_hosts=[f"{name}:*" for name in ("mcp-prometheus", "localhost", "127.0.0.1")]
        + [host, f"{host}:{port}"],
        allowed_origins=[],  # No browser reaches this server; Caddy has no route to it.
    )
