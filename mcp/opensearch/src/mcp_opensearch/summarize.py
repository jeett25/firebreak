"""Turn OpenSearch's raw hits into something small enough to put in a prompt.

Pure functions over plain data: no HTTP and no clock, so they can be exercised against a recorded
payload. There are two separate reductions here and both matter.

*Per line.* A log document's `_source` in this lab averages 2.7 kB -- 50 error documents measured
on 2026-12-23 came to 133,324 bytes of JSON -- and most of it is the resource block:
`host.cpu.cache.l2.size`, `process.command_args`, `telemetry.sdk.version` and thirty more fields
that are identical on every line from that service and say nothing about the incident. What
an SRE reads is the timestamp, the service, the level, the message, the trace id and the exception.
That is what is kept.

*Across lines.* Twenty near-identical log lines are worth less to an agent than twenty different
ones, and a log flood is almost always the same line repeated. Lines are therefore fingerprinted --
ids and numbers replaced by placeholders -- and identical fingerprints collapse into one entry with
a `repeated` count and a `first_time`. A flood of 200 "connection refused" becomes one line that
says 200, which is both smaller and more informative: the count is the finding.
"""

import re
from datetime import UTC, datetime
from typing import Any

from .models import (
    LogLine,
    LogSearchResult,
    LogServicesResult,
    LogVolumeResult,
    ServiceCount,
    ServiceLogCounts,
    VolumeBucket,
)
from .timeparse import to_iso

# Order matters: the UUID form would otherwise be chewed up by the hex and number rules.
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
_HEX = re.compile(r"\b[0-9a-f]{8,}\b", re.I)  # trace ids, span ids, order ids
_NUMBER = re.compile(r"\d+(?:\.\d+)?")  # durations, ports, counts, sizes
_WHITESPACE = re.compile(r"\s+")
_FINGERPRINT_CHARS = 300


def fingerprint(message: str) -> str:
    """A stable key for "the same log line, different values".

    Without the number rule, `GetProduct took 2.6s` and `GetProduct took 3.1s` are nine distinct
    messages instead of one finding that says "nine slow queries".
    """
    text = _UUID.sub("<id>", message)
    text = _HEX.sub("<id>", text)
    text = _NUMBER.sub("<n>", text)
    return _WHITESPACE.sub(" ", text).strip()[:_FINGERPRINT_CHARS]


def _clip(value: Any, limit: int) -> tuple[str | None, bool]:
    """Cut a string to `limit` characters and say whether it was cut."""
    if value is None:
        return None, False
    text = str(value)
    if len(text) <= limit:
        return text, False
    return text[:limit].rstrip() + "...", True


def flatten(source: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """Flatten a hit's `_source` to dotted keys, e.g. `attributes.exception.message`.

    Documents in this index arrive both nested (`{"attributes": {"exception": {"message": ...}}}`)
    and partly flat (`{"attributes": {"exception.message": ...}}`) depending on which
    instrumentation wrote them. Flattening once means every field lookup below works either way; a
    hit that looks empty because the field was flat is the kind of bug that makes an agent report
    "no errors found".
    """
    flat: dict[str, Any] = {}
    for key, value in source.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict):
            flat.update(flatten(value, f"{path}."))
        else:
            flat[path] = value
    return flat


def _first(flat: dict[str, Any], *paths: str) -> Any:
    for path in paths:
        value = flat.get(path)
        if value not in (None, ""):
            return value
    return None


def _to_line(source: dict[str, Any], *, max_body: int) -> LogLine:
    flat = flatten(source)
    message, cut_body = _clip(flat.get("body", ""), max_body)
    error_message, cut_error = _clip(
        _first(flat, "attributes.exception.message", "attributes.err.message"), max_body
    )
    return LogLine(
        time=str(_first(flat, "@timestamp", "observedTimestamp") or ""),
        service=_first(flat, "resource.service.name"),
        level=_first(flat, "severity.text"),
        level_number=_first(flat, "severity.number"),
        message=message or "",
        message_truncated=cut_body or cut_error,
        trace_id=_first(flat, "traceId", "attributes.trace_id"),
        span_id=_first(flat, "spanId", "attributes.span_id"),
        error_type=_first(flat, "attributes.exception.type", "attributes.err.type"),
        error_message=error_message,
        http_status=_first(flat, "attributes.http.response.status_code"),
        grpc_status=_first(flat, "attributes.rpc.grpc.status_code"),
        url_path=_first(flat, "attributes.url.path"),
    )


def _collapse(lines: list[LogLine]) -> list[LogLine]:
    """Group by (service, fingerprint), keeping the newest line of each group as the exemplar.

    The newest is kept rather than the oldest because the newest carries the live trace id, which
    is the one still being investigated -- but `first_time` keeps the onset, which is what dates
    the incident.
    """
    groups: dict[tuple[str | None, str], LogLine] = {}
    counts: dict[tuple[str | None, str], int] = {}
    earliest: dict[tuple[str | None, str], str] = {}
    for line in lines:  # input is newest-first, so the first seen is the exemplar
        key = (line.service, fingerprint(line.message))
        counts[key] = counts.get(key, 0) + 1
        groups.setdefault(key, line)
        if line.time and (key not in earliest or line.time < earliest[key]):
            earliest[key] = line.time
    collapsed: list[LogLine] = []
    for key, line in groups.items():
        count = counts[key]
        collapsed.append(
            line.model_copy(
                update={
                    "repeated": count,
                    "first_time": earliest.get(key) if count > 1 else None,
                }
            )
        )
    # Loudest first, then newest: in a flood, the count is the finding.
    collapsed.sort(key=lambda entry: entry.time, reverse=True)
    collapsed.sort(key=lambda entry: entry.repeated, reverse=True)
    return collapsed


def summarize_search(
    payload: dict[str, Any],
    *,
    index_pattern: str,
    start: float,
    end: float,
    service: str | None,
    level: str | None,
    text: str | None,
    trace_id: str | None,
    max_body: int,
    collapse_repeats: bool,
) -> LogSearchResult:
    hits = payload.get("hits", {})
    raw = hits.get("hits", [])
    total = (hits.get("total") or {}).get("value", len(raw))

    lines = [_to_line(hit.get("_source", {}), max_body=max_body) for hit in raw]
    if collapse_repeats:
        lines = _collapse(lines)

    notes: list[str] = []
    if total == 0:
        notes.append(
            "Nothing matched. Check the service name with log_services (names are exact, e.g. "
            "'payment' not 'payment-service'), widen the window, or drop the text filter -- full "
            "text uses AND across words, so every word must appear."
        )
    if total > len(raw):
        notes.append(
            f"{total} lines matched; the newest {len(raw)} were read. Narrow the window or add a "
            "service/level filter rather than raising the limit -- or use log_volume to see the "
            "shape of all of them at once."
        )
    if collapse_repeats and len(lines) < len(raw):
        notes.append(
            f"{len(raw)} lines collapsed into {len(lines)} distinct "
            f"{'message' if len(lines) == 1 else 'messages'}; `repeated` says how many of each."
        )
    if level and level in ("warn", "error", "fatal"):
        notes.append(
            "A level filter excludes lines with no severity field at all, which in this lab is "
            "every frontend-proxy access log."
        )

    return LogSearchResult(
        index_pattern=index_pattern,
        start=to_iso(start),
        end=to_iso(end),
        service=service,
        level=level,
        text=text,
        trace_id=trace_id,
        lines=lines,
        lines_returned=len(lines),
        hits_scanned=len(raw),
        hits_total=total,
        truncated=total > len(raw),
        collapsed=collapse_repeats and len(lines) < len(raw),
        note=" ".join(notes) or None,
    )


def _bucket_time(raw: dict[str, Any]) -> str | None:
    """`max` on a date field comes back as epoch milliseconds in `value`, with the string beside
    it in `value_as_string` -- but only sometimes, so both are handled."""
    if raw.get("value_as_string"):
        return str(raw["value_as_string"])
    value = raw.get("value")
    if value is None:
        return None
    return datetime.fromtimestamp(value / 1000, UTC).isoformat(timespec="seconds")


def summarize_services(
    payload: dict[str, Any],
    *,
    index_pattern: str,
    start: float,
    end: float,
    limit: int,
) -> LogServicesResult:
    aggregation = (payload.get("aggregations") or {}).get("services", {})
    buckets = aggregation.get("buckets", [])
    other = aggregation.get("sum_other_doc_count", 0)
    lines_total = ((payload.get("hits") or {}).get("total") or {}).get("value", 0)

    services = [
        ServiceLogCounts(
            service=str(bucket["key"]),
            lines=bucket["doc_count"],
            errors=(bucket.get("errors") or {}).get("doc_count", 0),
            warnings=(bucket.get("warnings") or {}).get("doc_count", 0),
            unleveled=(bucket.get("unleveled") or {}).get("doc_count", 0),
            last_seen=_bucket_time(bucket.get("last_seen") or {}),
        )
        for bucket in buckets
    ]

    note = None
    if not services:
        note = (
            "No service logged anything in this window. The lab may not be running, or the window "
            "may predate the current daily index."
        )
    elif other:
        note = (
            f"The {len(services)} busiest services are shown; {other} lines came from services "
            "not listed. Raise limit to see them."
        )
    return LogServicesResult(
        index_pattern=index_pattern,
        start=to_iso(start),
        end=to_iso(end),
        services=services,
        services_returned=len(services),
        services_total=len(services) + (1 if other else 0),
        lines_total=lines_total,
        truncated=bool(other),
        note=note,
    )


def summarize_volume(
    payload: dict[str, Any],
    *,
    index_pattern: str,
    start: float,
    end: float,
    interval_seconds: float,
    service: str | None,
    level: str | None,
    text: str | None,
) -> LogVolumeResult:
    aggregations = payload.get("aggregations") or {}
    raw_buckets = (aggregations.get("over_time") or {}).get("buckets", [])
    total = ((payload.get("hits") or {}).get("total") or {}).get("value", 0)

    buckets = [
        VolumeBucket(
            t=bucket.get("key_as_string")
            or datetime.fromtimestamp(bucket["key"] / 1000, UTC).isoformat(timespec="seconds"),
            count=bucket["doc_count"],
        )
        for bucket in raw_buckets
    ]
    peak = max(buckets, key=lambda b: b.count) if buckets else None
    first_nonzero = next((b for b in buckets if b.count), None)

    by_service = [
        ServiceCount(service=str(bucket["key"]), count=bucket["doc_count"])
        for bucket in (aggregations.get("by_service") or {}).get("buckets", [])
    ]

    note = None
    if total == 0:
        note = (
            "Nothing matched in this window, so every bucket is zero. That is itself a finding if "
            "you expected errors here -- widen the window before concluding the service is fine."
        )
    elif first_nonzero and first_nonzero is not buckets[0]:
        note = (
            f"The first {buckets.index(first_nonzero)} buckets are empty: nothing matched before "
            f"{first_nonzero.t}, which is the best available onset time at this resolution."
        )
    return LogVolumeResult(
        index_pattern=index_pattern,
        start=to_iso(start),
        end=to_iso(end),
        service=service,
        level=level,
        text=text,
        interval_seconds=interval_seconds,
        buckets=buckets,
        total=total,
        peak_count=peak.count if peak else 0,
        peak_at=peak.t if peak else None,
        first_nonzero_at=first_nonzero.t if first_nonzero else None,
        by_service=by_service,
        note=note,
    )
