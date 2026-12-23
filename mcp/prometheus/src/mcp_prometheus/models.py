"""The shapes the tools return.

These are the server's contract with the agent twice over: the MCP SDK turns them into the tool's
`outputSchema`, so the model is told the shape before it calls, and Pydantic validates the result
on the way out. Field descriptions are part of the schema, so they are written for the model.
"""

from pydantic import BaseModel, Field


class InstantSeries(BaseModel):
    """One series at one moment."""

    metric: str | None = Field(None, description="The metric name, if the result has one.")
    labels: dict[str, str] = Field(
        default_factory=dict, description="Labels other than the metric name."
    )
    value: float = Field(..., description="The value at the queried time.")


class InstantQueryResult(BaseModel):
    expr: str
    at: str = Field(..., description="The instant queried, ISO-8601 UTC.")
    result_type: str = Field(..., description="vector, scalar, string or matrix.")
    series: list[InstantSeries] = Field(default_factory=list)
    series_returned: int
    series_total: int = Field(..., description="How many series Prometheus had before capping.")
    truncated: bool = Field(
        ..., description="True when series_total > series_returned: some series are NOT shown."
    )
    note: str | None = Field(
        None, description="Anything the caller must know, such as an empty result."
    )


class SamplePoint(BaseModel):
    t: str = Field(..., description="ISO-8601 UTC timestamp.")
    v: float


class RangeSeries(BaseModel):
    """A series over a window, described by its shape rather than every point."""

    metric: str | None = None
    labels: dict[str, str] = Field(default_factory=dict)
    points: int = Field(..., description="How many points the series actually had.")
    min: float
    max: float
    avg: float
    first: float
    last: float
    peak_at: str = Field(..., description="When `max` occurred, ISO-8601 UTC.")
    direction: str = Field(
        ..., description="rising, falling or flat: the first third of the window against the last."
    )
    samples: list[SamplePoint] = Field(
        default_factory=list,
        description="Evenly spaced points showing the shape. NOT every point in the window.",
    )


class RangeQueryResult(BaseModel):
    expr: str
    start: str
    end: str
    step_seconds: float
    series: list[RangeSeries] = Field(default_factory=list)
    series_returned: int
    series_total: int
    truncated: bool
    note: str | None = None


class MetricListResult(BaseModel):
    pattern: str | None = Field(None, description="The substring filter that was applied, if any.")
    names: list[str] = Field(default_factory=list)
    names_returned: int
    names_total: int
    truncated: bool
    note: str | None = None


class ActiveAlert(BaseModel):
    name: str = Field(..., description="The alert rule name, e.g. ServiceHighErrorRate.")
    state: str = Field(..., description="firing or pending.")
    severity: str | None = None
    service: str | None = Field(
        None, description="The service_name label, pulled out because it is the usual suspect."
    )
    active_since: str | None = Field(None, description="When the alert first became active.")
    active_for_seconds: float | None = None
    value: float | None = Field(None, description="The rule expression's value when it fired.")
    summary: str | None = Field(None, description="The rule's summary annotation.")
    description: str | None = None
    labels: dict[str, str] = Field(default_factory=dict)


class AlertsResult(BaseModel):
    state_filter: str | None = None
    alerts: list[ActiveAlert] = Field(default_factory=list)
    alerts_returned: int
    alerts_total: int
    truncated: bool
    note: str | None = None
