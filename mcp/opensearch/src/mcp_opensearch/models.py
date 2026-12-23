"""The shapes the tools return.

These are the server's contract with the agent twice over: the MCP SDK turns them into the tool's
`outputSchema`, so the model is told the shape before it calls, and Pydantic validates the result
on the way out. Field descriptions are part of the schema, so they are written for the model.
"""

from pydantic import BaseModel, Field


class LogLine(BaseModel):
    """One log line, or one group of log lines that said the same thing."""

    time: str = Field(..., description="When it was logged, ISO-8601 UTC. Newest lines come first.")
    service: str | None = Field(None, description="resource.service.name, e.g. 'payment'.")
    level: str | None = Field(
        None,
        description=(
            "Severity as the service wrote it. Spellings are inconsistent across services "
            "('ERROR', 'error', 'Information'); `level_number` is the reliable one."
        ),
    )
    level_number: int | None = Field(
        None, description="OTel severity number: 9=INFO, 13=WARN, 17=ERROR. Absent on some logs."
    )
    message: str = Field(..., description="The log body, truncated. See `message_truncated`.")
    message_truncated: bool = Field(False, description="True when the body was cut short.")
    trace_id: str | None = Field(
        None, description="Pass this to mcp-jaeger's get_trace to see the request it belongs to."
    )
    span_id: str | None = None
    error_type: str | None = Field(
        None, description="exception.type or err.type, when the line carried one."
    )
    error_message: str | None = Field(
        None, description="exception.message or err.message, truncated the same way."
    )
    http_status: int | None = Field(None, description="HTTP response status, when present.")
    grpc_status: int | None = Field(None, description="gRPC status code, when present.")
    url_path: str | None = None
    repeated: int = Field(
        1,
        description=(
            "How many lines in the window said this same thing, ignoring ids and numbers. "
            "1 means it happened once. Only above 1 when collapse_repeats was on."
        ),
    )
    first_time: str | None = Field(
        None, description="Earliest of the repeats, when `repeated` > 1. Use it to date the onset."
    )


class LogSearchResult(BaseModel):
    index_pattern: str
    start: str = Field(..., description="Start of the window searched, ISO-8601 UTC.")
    end: str
    service: str | None = Field(None, description="The service filter that was applied, if any.")
    level: str | None = Field(None, description="The minimum level filter, if any.")
    text: str | None = Field(None, description="The full-text query, if any.")
    trace_id: str | None = None
    lines: list[LogLine] = Field(default_factory=list)
    lines_returned: int = Field(..., description="How many entries are in `lines`.")
    hits_scanned: int = Field(
        ..., description="How many documents were read to build these lines (the capped fetch)."
    )
    hits_total: int = Field(
        ..., description="How many documents matched in OpenSearch, before any cap."
    )
    truncated: bool = Field(
        ...,
        description="True when hits_total > hits_scanned: matching lines are NOT shown. Narrow the "
        "window or add a service/level filter rather than raising the limit.",
    )
    collapsed: bool = Field(
        ..., description="True when identical messages were grouped, so read `repeated`."
    )
    note: str | None = Field(
        None, description="Anything the caller must know, such as an empty result or what was cut."
    )


class ServiceLogCounts(BaseModel):
    service: str
    lines: int = Field(..., description="Total log lines from this service in the window.")
    errors: int = Field(..., description="Lines at ERROR or worse.")
    warnings: int = Field(..., description="Lines at WARN or worse (so errors are included).")
    unleveled: int = Field(
        ..., description="Lines with no severity at all, e.g. proxy access logs. Not in the above."
    )
    last_seen: str | None = Field(None, description="Most recent line from this service.")


class LogServicesResult(BaseModel):
    index_pattern: str
    start: str
    end: str
    services: list[ServiceLogCounts] = Field(
        default_factory=list,
        description="Busiest first. Names are spelled exactly as a filter must spell them.",
    )
    services_returned: int
    services_total: int
    lines_total: int = Field(..., description="Log lines in the window across all services.")
    truncated: bool
    note: str | None = None


class ServiceCount(BaseModel):
    service: str
    count: int


class VolumeBucket(BaseModel):
    t: str = Field(..., description="Start of the bucket, ISO-8601 UTC.")
    count: int


class LogVolumeResult(BaseModel):
    index_pattern: str
    start: str
    end: str
    service: str | None = None
    level: str | None = None
    text: str | None = None
    interval_seconds: float = Field(..., description="Width of each bucket.")
    buckets: list[VolumeBucket] = Field(
        default_factory=list,
        description=(
            "In time order, including empty buckets. Bucket starts are aligned to the clock, not "
            "to `start`, so the first and last bucket can be partial and you may get one bucket "
            "more than you asked for. Date an onset from `first_nonzero_at` to the resolution of "
            "`interval_seconds`, not to the second."
        ),
    )
    total: int = Field(..., description="Matching lines across the whole window.")
    peak_count: int = Field(..., description="The largest bucket's count.")
    peak_at: str | None = Field(None, description="When the largest bucket started.")
    first_nonzero_at: str | None = Field(
        None, description="Start of the first bucket with any match: roughly when this began."
    )
    by_service: list[ServiceCount] = Field(
        default_factory=list, description="Which services the matches came from, busiest first."
    )
    note: str | None = None
