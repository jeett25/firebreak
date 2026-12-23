"""Turn Jaeger's OTLP JSON into something small enough to put in a prompt.

Pure functions over plain data: no HTTP and no clock, so they can be exercised against a recorded
payload. This module is the reason the server exists. Two traces of `checkout` over half an hour
measured **97,373 bytes** of OTLP JSON -- roughly 24k tokens for two traces -- because every span
is shipped with its service's full resource block (`host.cpu.model.id`, `process.command_args`,
the SDK version) and every attribute value is wrapped in a oneOf envelope. Twenty traces came to
1.92 MB; four hundred came to 12.4 MB.

The shrinking happens in two steps, matching how a person reads a trace:

* `summarize_search` returns one line per trace -- id, root, duration, span count, error count --
  so the agent chooses before it pays.
* `condense_trace` returns the interesting spans of one trace: every error span, every ancestor of
  an error span so the call path is visible, the slowest chain from the root, and then the slowest
  remaining spans until the cap. Everything else is dropped and the drop is reported.
"""

from typing import Any

from .models import (
    DependencyResult,
    OperationInfo,
    ServiceEdge,
    ServiceListResult,
    SpanNode,
    TraceDetail,
    TraceSearchResult,
    TraceSummary,
)
from .timeparse import to_iso

# OTLP span kinds are integers on the wire.
_KINDS = {0: "unspecified", 1: "internal", 2: "server", 3: "client", 4: "producer", 5: "consumer"}
# OTLP status codes: 0 unset, 1 ok, 2 error.
_STATUS = {0: "unset", 1: "ok", 2: "error"}

# The only span attributes worth a token. Everything else -- and the whole resource block, which is
# where `host.cpu.cache.l2.size` and `process.command_args` live -- is dropped. This is an
# allow-list rather than a deny-list because new instrumentation adds noise faster than signal.
_KEY_ATTRIBUTES = (
    "http.request.method",
    "http.response.status_code",
    "url.path",
    "http.route",
    "rpc.service",
    "rpc.method",
    "rpc.grpc.status_code",
    "db.system",
    "db.namespace",
    "messaging.system",
    "messaging.operation",
    "server.address",
    "error.type",
    "exception.type",
    "feature_flag.key",
    "app.payment.charged",
)
_MAX_ATTRIBUTE_VALUE = 160
_MAX_ERROR_MESSAGE = 300
_NANOS_PER_MS = 1_000_000


def attr_value(wrapped: Any) -> str | None:
    """Unwrap OTLP's oneOf value envelope: `{"stringValue": "x"}`, `{"intValue": "7"}`, ...

    Returned as text because these only ever go into a prompt, and a model reads "404" the same
    whether it arrived as a string or an int.
    """
    if not isinstance(wrapped, dict):
        return None
    for key in ("stringValue", "intValue", "doubleValue", "boolValue"):
        if key in wrapped:
            value = wrapped[key]
            return str(value).lower() if isinstance(value, bool) else str(value)
    if "arrayValue" in wrapped:
        values = (wrapped["arrayValue"] or {}).get("values") or []
        return ",".join(filter(None, (attr_value(v) for v in values)))
    return None


def attributes_as_dict(raw: Any) -> dict[str, str]:
    """OTLP ships attributes as a list of {key, value}; turn it into a plain mapping."""
    out: dict[str, str] = {}
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        key = item.get("key")
        value = attr_value(item.get("value"))
        if key and value is not None:
            out[key] = value
    return out


def _round_ms(nanos: float) -> float:
    return round(nanos / _NANOS_PER_MS, 3)


def _span_error(span: dict[str, Any]) -> str | None:
    """The best available error text: the status message, else an `exception` event's message.

    Both come from instrumented application code, so this is untrusted data that happens to be
    the single most useful string in the whole trace.
    """
    status = span.get("status") or {}
    message = status.get("message")
    if not message:
        for event in span.get("events") or []:
            if event.get("name") == "exception":
                event_attributes = attributes_as_dict(event.get("attributes"))
                message = event_attributes.get("exception.message") or event_attributes.get(
                    "exception.type"
                )
                if message:
                    break
    if not message:
        return None
    return str(message)[:_MAX_ERROR_MESSAGE]


def _resource_service(resource: Any) -> str | None:
    if not isinstance(resource, dict):
        return None
    for item in resource.get("attributes") or []:
        if isinstance(item, dict) and item.get("key") == "service.name":
            return attr_value(item.get("value"))
    return None


class _Span:
    """A span flattened to the handful of fields anything downstream needs.

    Built once per span and then reused by both the search summary and the tree builder, so the
    OTLP envelope is unwrapped exactly once per span rather than once per view.
    """

    __slots__ = (
        "attributes",
        "duration_nanos",
        "error",
        "kind",
        "name",
        "parent_id",
        "service",
        "span_id",
        "start_nanos",
        "status",
        "trace_id",
    )

    def __init__(self, span: dict[str, Any], service: str | None):
        self.trace_id: str = span.get("traceId", "")
        self.span_id: str = span.get("spanId", "")
        self.parent_id: str = span.get("parentSpanId") or ""
        self.name: str = span.get("name") or "(unnamed)"
        self.service = service
        self.kind: str = _KINDS.get(span.get("kind", 0), "unspecified")
        self.start_nanos = int(span.get("startTimeUnixNano") or 0)
        end = int(span.get("endTimeUnixNano") or 0)
        self.duration_nanos = max(0, end - self.start_nanos)
        self.status: str = _STATUS.get((span.get("status") or {}).get("code", 0), "unset")
        self.error = _span_error(span) if self.status == "error" else None
        all_attributes = attributes_as_dict(span.get("attributes"))
        self.attributes = {
            key: all_attributes[key][:_MAX_ATTRIBUTE_VALUE]
            for key in _KEY_ATTRIBUTES
            if key in all_attributes
        }


def flatten(resource_spans: list[dict[str, Any]]) -> dict[str, list[_Span]]:
    """Group every span by trace id, carrying its service name down from the resource block.

    Jaeger batches by resource, not by trace, so one `resourceSpans` entry holds spans of several
    traces and one trace's spans are spread over many entries. Nothing can be said about a trace
    until this regrouping has happened.
    """
    traces: dict[str, list[_Span]] = {}
    for resource_span in resource_spans:
        service = _resource_service(resource_span.get("resource"))
        for scope_span in resource_span.get("scopeSpans") or []:
            for raw in scope_span.get("spans") or []:
                span = _Span(raw, service)
                if span.trace_id:
                    traces.setdefault(span.trace_id, []).append(span)
    return traces


def _root_of(spans: list[_Span]) -> _Span:
    """The span with no parent inside this trace. Falls back to the earliest span, because a trace
    whose root span has aged out of storage is common and must not crash the tool."""
    ids = {span.span_id for span in spans}
    roots = [span for span in spans if not span.parent_id or span.parent_id not in ids]
    return min(roots or spans, key=lambda span: span.start_nanos)


def _trace_summary(trace_id: str, spans: list[_Span]) -> TraceSummary:
    root = _root_of(spans)
    begin = min(span.start_nanos for span in spans)
    finish = max(span.start_nanos + span.duration_nanos for span in spans)
    errors = [span for span in spans if span.status == "error"]
    # Call order, not alphabetical: "frontend -> checkout -> payment" is itself a finding.
    services: list[str] = []
    for span in sorted(spans, key=lambda span: span.start_nanos):
        if span.service and span.service not in services:
            services.append(span.service)
    return TraceSummary(
        trace_id=trace_id,
        root_service=root.service,
        root_operation=root.name,
        start=to_iso(begin / 1e9) if begin else None,
        duration_ms=_round_ms(finish - begin),
        span_count=len(spans),
        error_count=len(errors),
        services=services,
        error_sample=_error_sample(errors),
    )


def _error_sample(errors: list[_Span]) -> str | None:
    """One line of error text for a trace summary.

    Many error spans carry no message at all: a gRPC client span gets `status.code = 2` and
    nothing else, because the message lives on the server span further down. Returning None there
    would tell the agent "6 errors and no information", so fall back to naming the first failing
    hop, which is still enough to decide whether to open the trace.
    """
    for span in sorted(errors, key=lambda span: span.start_nanos):
        if span.error:
            return span.error
    if not errors:
        return None
    first = min(errors, key=lambda span: span.start_nanos)
    return f"{first.service}/{first.name}: error status, no message (open the trace for the cause)"


def summarize_search(
    resource_spans: list[dict[str, Any]],
    *,
    service: str | None,
    operation: str | None,
    start: float,
    end: float,
    limit: int,
    errors_only: bool,
    upstream_bytes: int,
) -> TraceSearchResult:
    """One line per trace, newest first, so the agent picks a trace before it pays for one."""
    traces = flatten(resource_spans)
    summaries = [_trace_summary(trace_id, spans) for trace_id, spans in traces.items()]

    matched_before_filter = len(summaries)
    if errors_only:
        summaries = [summary for summary in summaries if summary.error_count > 0]

    # Newest first: in an incident the trace that just failed is the one to open.
    summaries.sort(key=lambda summary: summary.start or "", reverse=True)
    total = len(summaries)
    shown = summaries[:limit]

    note = None
    if matched_before_filter == 0:
        note = (
            "Jaeger has no traces for this service and window. Check the name with list_services "
            "(it is case-sensitive and 404s on a typo), or widen the window: this lab keeps "
            "traces in memory, so anything older than a few hours is gone."
        )
    elif total == 0:
        note = (
            f"{matched_before_filter} traces matched but none contains an error span. A failing "
            "service does not always produce error spans; check Prometheus for the error ratio, "
            "and try errors_only=false to see the slow-but-successful traces."
        )
    elif total > len(shown):
        note = (
            f"Showing the {len(shown)} newest traces of {total}. Raise `limit`, or narrow the "
            "window, rather than assuming these are all of them."
        )
    return TraceSearchResult(
        service=service,
        operation=operation,
        start=to_iso(start),
        end=to_iso(end),
        traces=shown,
        traces_returned=len(shown),
        traces_total=total,
        truncated=total > len(shown),
        errors_only=errors_only,
        upstream_bytes=upstream_bytes,
        note=note,
    )


def _critical_path(spans: list[_Span], root: _Span) -> set[str]:
    """The slowest chain from the root: at each level descend into the longest-running child.

    This is a cheap stand-in for a real critical path (which would account for sibling overlap),
    and for an SRE question -- "where did the time go" -- it lands on the same spans.
    """
    children: dict[str, list[_Span]] = {}
    for span in spans:
        children.setdefault(span.parent_id, []).append(span)
    path = {root.span_id}
    current = root
    while True:
        options = children.get(current.span_id) or []
        if not options:
            return path
        current = max(options, key=lambda span: span.duration_nanos)
        if current.span_id in path:  # a cycle would otherwise loop forever
            return path
        path.add(current.span_id)


def condense_trace(
    resource_spans: list[dict[str, Any]],
    *,
    trace_id: str,
    max_spans: int,
    upstream_bytes: int,
) -> TraceDetail:
    """Shrink one trace to the spans that answer "what failed, where, and how long did it take".

    Selection is by priority, not by position: errors first (and every ancestor of an error, so
    the call path to it is intact), then the slowest chain from the root, then the slowest spans
    left over. The result is sorted back into tree order, because a span list that is not in tree
    order is unreadable whatever is in it.
    """
    traces = flatten(resource_spans)
    spans = traces.get(trace_id) or (next(iter(traces.values())) if len(traces) == 1 else [])
    if not spans:
        return TraceDetail(
            trace_id=trace_id,
            duration_ms=0.0,
            span_count=0,
            error_count=0,
            spans=[],
            spans_returned=0,
            truncated=False,
            upstream_bytes=upstream_bytes,
            note=(
                "No trace with this id is in Jaeger. Ids are 32 hex characters; this lab keeps "
                "traces in memory, so an id from more than a few hours ago is gone. Use "
                "search_traces to get a current id."
            ),
        )

    root = _root_of(spans)
    by_id = {span.span_id: span for span in spans}
    begin = min(span.start_nanos for span in spans)
    finish = max(span.start_nanos + span.duration_nanos for span in spans)
    errors = [span for span in spans if span.status == "error"]
    critical = _critical_path(spans, root)

    keep: dict[str, _Span] = {root.span_id: root}
    for span in errors:  # an error and the chain of callers that will see it
        current: _Span | None = span
        seen: set[str] = set()
        while current is not None and current.span_id not in seen:
            seen.add(current.span_id)
            keep[current.span_id] = current
            current = by_id.get(current.parent_id)
    for span_id in critical:
        keep.setdefault(span_id, by_id[span_id])
    # Whatever room is left goes to the slowest spans: a 2-second span nobody asked about is
    # usually the answer when there is no error at all.
    for span in sorted(spans, key=lambda span: span.duration_nanos, reverse=True):
        if len(keep) >= max_spans:
            break
        keep.setdefault(span.span_id, span)

    nodes, orphans = _as_tree(spans, root, keep, begin=begin, critical=critical)

    dropped = len(spans) - len(nodes)
    notes: list[str] = []
    if dropped > 0:
        notes.append(
            f"{dropped} of {len(spans)} spans are not shown. Kept: every error span and its "
            "callers, the slowest chain from the root, then the slowest spans remaining. `depth` "
            "shows nesting, so a jump in depth between two rows means spans were dropped between "
            "them. Raise `max_spans` if the path still has a hole in it."
        )
    if orphans:
        # Common on a trace that is still in flight, which in this lab is most of them: the child
        # span reached storage before its parent did. Saying so stops the agent reading a run of
        # depth-0 rows as several separate root spans.
        notes.append(
            f"The last {orphans} span(s) are shown at depth 0 because their parent span is not in "
            "storage, not because they are roots. The trace is probably still in flight; fetch it "
            "again in a minute for the full path."
        )
    note = " ".join(notes) or None
    if note is None and not errors:
        note = (
            "No span in this trace has an error status. The failure may be a slow success, or it "
            "may be reported only in the logs: check search_logs for the slowest service here."
        )

    services: list[str] = []
    for span in sorted(spans, key=lambda span: span.start_nanos):
        if span.service and span.service not in services:
            services.append(span.service)

    return TraceDetail(
        trace_id=trace_id,
        root_service=root.service,
        root_operation=root.name,
        start=to_iso(begin / 1e9) if begin else None,
        duration_ms=_round_ms(finish - begin),
        span_count=len(spans),
        error_count=len(errors),
        services=services,
        spans=nodes,
        spans_returned=len(nodes),
        truncated=dropped > 0,
        upstream_bytes=upstream_bytes,
        note=note,
    )


def _as_tree(
    spans: list[_Span],
    root: _Span,
    keep: dict[str, _Span],
    *,
    begin: int,
    critical: set[str],
) -> tuple[list[SpanNode], int]:
    """Walk the full tree depth-first and emit only the kept spans, with their real depth.

    Returns the nodes and how many of them are orphans appended at the end, so the caller can say
    in the note that their depth 0 means "parent missing", not "root".

    Walking the full tree rather than the kept subset is what makes `depth` honest: a kept span
    whose parent was dropped still reports the depth it has in the real trace, so a gap in the
    numbers is visible rather than silently closed up.
    """
    children: dict[str, list[_Span]] = {}
    for span in spans:
        children.setdefault(span.parent_id, []).append(span)
    for siblings in children.values():
        siblings.sort(key=lambda span: span.start_nanos)

    nodes: list[SpanNode] = []
    # Explicit stack rather than recursion: a pathological trace is deep, and this runs per call.
    stack: list[tuple[_Span, int]] = [(root, 0)]
    visited: set[str] = set()
    while stack:
        span, depth = stack.pop()
        if span.span_id in visited:
            continue
        visited.add(span.span_id)
        if span.span_id in keep:
            nodes.append(
                SpanNode(
                    depth=depth,
                    span_id=span.span_id,
                    service=span.service,
                    operation=span.name,
                    kind=span.kind,
                    start_offset_ms=_round_ms(span.start_nanos - begin),
                    duration_ms=_round_ms(span.duration_nanos),
                    status=span.status,
                    error=span.error,
                    on_critical_path=span.span_id in critical,
                    attributes=span.attributes,
                )
            )
        for child in reversed(children.get(span.span_id) or []):
            stack.append((child, depth + 1))
    # Orphans: spans whose parent is missing from storage would otherwise vanish entirely.
    orphans = 0
    for span_id, span in keep.items():
        if span_id not in visited:
            orphans += 1
            nodes.append(
                SpanNode(
                    depth=0,
                    span_id=span_id,
                    service=span.service,
                    operation=span.name,
                    kind=span.kind,
                    start_offset_ms=_round_ms(span.start_nanos - begin),
                    duration_ms=_round_ms(span.duration_nanos),
                    status=span.status,
                    error=span.error,
                    on_critical_path=False,
                    attributes=span.attributes,
                )
            )
    return nodes, orphans


def summarize_dependencies(
    raw: list[dict[str, Any]], *, start: float, end: float, limit: int
) -> DependencyResult:
    """Jaeger's dependency list is already small; the value added here is ordering and the
    reverse index. An agent holding a failing service needs its callers, and computing that from
    a flat edge list is exactly the kind of bookkeeping models get wrong."""
    edges = [
        ServiceEdge(
            parent=str(item.get("parent", "")),
            child=str(item.get("child", "")),
            call_count=int(item.get("callCount") or 0),
        )
        for item in raw
        if item.get("parent") and item.get("child")
    ]
    edges.sort(key=lambda edge: edge.call_count, reverse=True)
    total = len(edges)
    shown = edges[:limit]

    callers: dict[str, list[str]] = {}
    for edge in shown:
        callers.setdefault(edge.child, []).append(edge.parent)

    note = None
    if total == 0:
        note = (
            "Jaeger computed no dependencies for this window. The dependency job runs over stored "
            "traces, so a window shorter than a few minutes, or a lab that has just started, has "
            "nothing in it. Widen `lookback`."
        )
    elif total > len(shown):
        note = f"Showing the {len(shown)} busiest edges of {total}; `callers` covers only those."
    return DependencyResult(
        start=to_iso(start),
        end=to_iso(end),
        edges=shown,
        edges_returned=len(shown),
        edges_total=total,
        truncated=total > len(shown),
        callers=callers,
        note=note,
    )


def summarize_services(
    services: list[str],
    operations: list[dict[str, Any]],
    *,
    service: str | None,
    limit: int,
) -> ServiceListResult:
    names = sorted(services)
    ops = [
        OperationInfo(name=str(item.get("name", "")), span_kind=item.get("spanKind"))
        for item in operations
        if item.get("name")
    ]
    # Server spans first: they are the service's own entry points, which is what an agent filtering
    # by operation almost always wants.
    ops.sort(key=lambda op: (op.span_kind != "server", op.name))
    shown_ops = ops[:limit]

    note = None
    if service and not ops:
        note = (
            f"Jaeger knows no operations for {service!r}. The name is case-sensitive and must "
            "match one in `services` exactly; it returns an empty list rather than an error for "
            "an unknown service."
        )
    elif len(ops) > len(shown_ops):
        note = f"Showing {len(shown_ops)} of {len(ops)} operations, server spans first."
    return ServiceListResult(
        services=names,
        services_returned=len(names),
        services_total=len(names),
        service=service,
        operations=shown_ops,
        operations_returned=len(shown_ops),
        operations_total=len(ops),
        truncated=len(ops) > len(shown_ops),
        note=note,
    )
