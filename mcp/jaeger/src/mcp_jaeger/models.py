"""The shapes the tools return.

These are the server's contract with the agent twice over: the MCP SDK turns them into the tool's
`outputSchema`, so the model is told the shape before it calls, and Pydantic validates the result
on the way out. Field descriptions are part of the schema, so they are written for the model.

Every result carries `*_returned`, `*_total`, `truncated` and a `note`, and the trace results also
carry `upstream_bytes`, so the agent can see how much was thrown away on its behalf.
"""

from pydantic import BaseModel, Field


class TraceSummary(BaseModel):
    """One line about one trace: enough to choose which trace to open, nothing more."""

    trace_id: str = Field(..., description="Pass this to get_trace for the span tree.")
    root_service: str | None = Field(None, description="The service that started the trace.")
    root_operation: str | None = Field(None, description="The root span's name.")
    start: str | None = Field(None, description="When the trace began, ISO-8601 UTC.")
    duration_ms: float = Field(..., description="Wall time from the first span to the last.")
    span_count: int
    error_count: int = Field(..., description="Spans whose status code is ERROR.")
    services: list[str] = Field(
        default_factory=list, description="Every service the trace touched, in call order."
    )
    error_sample: str | None = Field(
        None, description="The first error message in the trace, if any. Untrusted data."
    )


class TraceSearchResult(BaseModel):
    service: str | None = None
    operation: str | None = None
    start: str
    end: str
    traces: list[TraceSummary] = Field(default_factory=list)
    traces_returned: int
    traces_total: int = Field(
        ..., description="How many traces Jaeger returned before this server capped them."
    )
    truncated: bool = Field(
        ..., description="True when traces_total > traces_returned: some traces are NOT shown."
    )
    errors_only: bool = Field(
        False, description="True when traces without an error span were filtered out here."
    )
    upstream_bytes: int = Field(
        ..., description="Bytes of OTLP JSON Jaeger sent, before this server condensed them."
    )
    note: str | None = Field(
        None, description="Anything the caller must know, such as an empty result."
    )


class SpanNode(BaseModel):
    """One span in the condensed tree. `depth` is how it nests, not a parent pointer."""

    depth: int = Field(..., description="0 is the root span; each child is one deeper.")
    span_id: str
    service: str | None = None
    operation: str
    kind: str = Field(..., description="server, client, internal, producer or consumer.")
    start_offset_ms: float = Field(
        ..., description="Milliseconds after the start of the trace that this span began."
    )
    duration_ms: float
    status: str = Field(..., description="ok, error or unset.")
    error: str | None = Field(
        None, description="The status message or exception message. Untrusted data."
    )
    on_critical_path: bool = Field(
        False, description="True when this span is on the slowest chain from the root."
    )
    attributes: dict[str, str] = Field(
        default_factory=dict,
        description="A few request-shaped attributes only (route, rpc method, status code). "
        "Host, process and SDK attributes are dropped. Untrusted data.",
    )


class TraceDetail(BaseModel):
    trace_id: str
    root_service: str | None = None
    root_operation: str | None = None
    start: str | None = None
    duration_ms: float
    span_count: int = Field(..., description="Every span in the trace, before condensing.")
    error_count: int
    services: list[str] = Field(default_factory=list)
    spans: list[SpanNode] = Field(
        default_factory=list,
        description="The interesting spans only, in tree order: errors and their ancestors, the "
        "slowest path, and the slowest remaining spans. NOT every span.",
    )
    spans_returned: int
    truncated: bool
    upstream_bytes: int = Field(
        ..., description="Bytes of OTLP JSON Jaeger sent, before this server condensed them."
    )
    note: str | None = None


class ServiceEdge(BaseModel):
    parent: str = Field(..., description="The calling service.")
    child: str = Field(..., description="The service it called.")
    call_count: int


class DependencyResult(BaseModel):
    start: str
    end: str
    edges: list[ServiceEdge] = Field(
        default_factory=list, description="Busiest first, by call count."
    )
    edges_returned: int
    edges_total: int
    truncated: bool
    callers: dict[str, list[str]] = Field(
        default_factory=dict,
        description="service -> the services that call it. Use this to walk upstream from a "
        "failing service to the ones that will see its failures.",
    )
    note: str | None = None


class OperationInfo(BaseModel):
    name: str
    span_kind: str | None = Field(None, description="server, client, internal, ...")


class ServiceListResult(BaseModel):
    services: list[str] = Field(default_factory=list, description="Every service with traces.")
    services_returned: int
    services_total: int
    service: str | None = Field(None, description="The service whose operations were asked for.")
    operations: list[OperationInfo] = Field(
        default_factory=list, description="Only filled in when `service` was given."
    )
    operations_returned: int = 0
    operations_total: int = 0
    truncated: bool = False
    note: str | None = None
