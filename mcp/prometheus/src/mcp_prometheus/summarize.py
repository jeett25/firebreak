"""Turn Prometheus's raw JSON into something small enough to put in a prompt.

Pure functions over plain data: no HTTP and no clock, so they can be exercised against a recorded
payload. The caps are the point. An uncapped `query_range` can return tens of thousands of numbers,
which costs real money per agent step and which no model reasons over. Every cap is also reported,
because a silent truncation is how an agent concludes "only two services are affected".
"""

from typing import Any

from .models import (
    ActiveAlert,
    AlertsResult,
    InstantQueryResult,
    InstantSeries,
    MetricListResult,
    RangeQueryResult,
    RangeSeries,
    SamplePoint,
)
from .timeparse import parse_time, to_iso

# Labels that say nothing about the incident and cost tokens on every series.
_NOISE_LABELS = frozenset({"collector_instance_id", "instance", "job", "service_instance_id"})
_MAX_LABEL_VALUE = 120


def round_sig(value: float, digits: int = 4) -> float:
    """Four significant figures. Keeps 0.0512 and 51200 readable, drops float noise."""
    if value == 0 or value != value or value in (float("inf"), float("-inf")):
        return value
    from math import floor, log10

    return round(value, -int(floor(log10(abs(value)))) + (digits - 1))


def _to_float(raw: Any) -> float:
    """Prometheus sends values as strings, including "NaN" and "+Inf"."""
    try:
        return float(raw)
    except (TypeError, ValueError):
        return float("nan")


def split_labels(metric: dict[str, str]) -> tuple[str | None, dict[str, str]]:
    name = metric.get("__name__")
    labels = {
        key: value[:_MAX_LABEL_VALUE]
        for key, value in metric.items()
        if key != "__name__" and key not in _NOISE_LABELS
    }
    return name, labels


def summarize_instant(
    data: dict[str, Any], *, expr: str, at: float, max_series: int
) -> InstantQueryResult:
    result_type = data.get("resultType", "vector")
    raw = data.get("result", [])

    if result_type == "scalar":
        timestamp, value = raw
        return InstantQueryResult(
            expr=expr,
            at=to_iso(timestamp),
            result_type=result_type,
            series=[InstantSeries(value=round_sig(_to_float(value)))],
            series_returned=1,
            series_total=1,
            truncated=False,
        )

    total = len(raw)
    series: list[InstantSeries] = []
    for item in raw[:max_series]:
        name, labels = split_labels(item.get("metric", {}))
        # A matrix here means the expression itself has a range selector; take its last point.
        if "values" in item:
            if not item["values"]:
                continue
            value = item["values"][-1][1]
        else:
            value = item.get("value", [None, "nan"])[1]
        series.append(
            InstantSeries(metric=name, labels=labels, value=round_sig(_to_float(value)))
        )

    note = None
    if total == 0:
        note = (
            "No series matched. The metric may not exist, the label filters may not match, or "
            "nothing was scraped at this instant. Try list_metrics, or widen the time range."
        )
    return InstantQueryResult(
        expr=expr,
        at=to_iso(at),
        result_type=result_type,
        series=series,
        series_returned=len(series),
        series_total=total,
        truncated=total > len(series),
        note=note,
    )


def _direction(values: list[float]) -> str:
    """Compare the first third of the window with the last third."""
    usable = [v for v in values if v == v]  # drop NaN
    if len(usable) < 3:
        return "flat"
    third = max(1, len(usable) // 3)
    head = sum(usable[:third]) / third
    tail = sum(usable[-third:]) / third
    span = max(abs(head), abs(tail))
    if span == 0 or abs(tail - head) < 0.05 * span:  # under 5% of scale is not a trend
        return "flat"
    return "rising" if tail > head else "falling"


def _even_samples(points: list[tuple[float, float]], count: int) -> list[SamplePoint]:
    """`count` evenly spaced points, always including the first and the last."""
    if len(points) <= count:
        chosen = points
    else:
        step = (len(points) - 1) / (count - 1)
        indexes = sorted({round(index * step) for index in range(count)})
        chosen = [points[index] for index in indexes]
    return [SamplePoint(t=to_iso(t), v=round_sig(v)) for t, v in chosen]


def summarize_range(
    data: dict[str, Any],
    *,
    expr: str,
    start: float,
    end: float,
    step: float,
    max_series: int,
    max_points: int,
) -> RangeQueryResult:
    raw = data.get("result", [])
    total = len(raw)

    # Busiest series first: an agent asking "what is broken" wants the worst offender, and the cap
    # should drop the quiet series, not whichever Prometheus happened to list last.
    def peak_of(item: dict[str, Any]) -> float:
        values = [_to_float(v) for _, v in item.get("values", [])]
        finite = [v for v in values if v == v]
        return max(finite) if finite else float("-inf")

    ordered = sorted(raw, key=peak_of, reverse=True)

    series: list[RangeSeries] = []
    for item in ordered[:max_series]:
        points = [(float(t), _to_float(v)) for t, v in item.get("values", [])]
        finite = [(t, v) for t, v in points if v == v]
        if not finite:
            continue
        values = [v for _, v in finite]
        peak_time = max(finite, key=lambda pair: pair[1])[0]
        name, labels = split_labels(item.get("metric", {}))
        series.append(
            RangeSeries(
                metric=name,
                labels=labels,
                points=len(points),
                min=round_sig(min(values)),
                max=round_sig(max(values)),
                avg=round_sig(sum(values) / len(values)),
                first=round_sig(values[0]),
                last=round_sig(values[-1]),
                peak_at=to_iso(peak_time),
                direction=_direction(values),
                samples=_even_samples(finite, max_points),
            )
        )

    note = None
    if total == 0:
        note = (
            "No series matched over this window. Check the metric name with list_metrics, or "
            "widen the window: this lab scrapes every 60s, so short windows can be empty."
        )
    elif total > len(series):
        note = (
            f"Showing the {len(series)} series with the highest peak, of {total}. "
            "Add a `by (...)` clause to the expression to aggregate rather than truncate."
        )
    return RangeQueryResult(
        expr=expr,
        start=to_iso(start),
        end=to_iso(end),
        step_seconds=step,
        series=series,
        series_returned=len(series),
        series_total=total,
        truncated=total > len(series),
        note=note,
    )


def summarize_metric_names(
    names: list[str], *, pattern: str | None, limit: int
) -> MetricListResult:
    matched = (
        [name for name in names if pattern.lower() in name.lower()] if pattern else list(names)
    )
    matched.sort()
    shown = matched[:limit]
    note = None
    if not matched:
        note = (
            f"No metric name contains {pattern!r}." if pattern else "Prometheus knows no metrics."
        )
    elif len(matched) > len(shown):
        note = f"{len(matched)} names matched; showing the first {len(shown)} alphabetically."
    return MetricListResult(
        pattern=pattern,
        names=shown,
        names_returned=len(shown),
        names_total=len(matched),
        truncated=len(matched) > len(shown),
        note=note,
    )


def summarize_alerts(
    raw: list[dict[str, Any]], *, state: str | None, limit: int, now: float
) -> AlertsResult:
    selected = [a for a in raw if state is None or a.get("state") == state]
    # Firing before pending, newest first: the thing that just broke is the thing to investigate.
    selected.sort(key=lambda a: (a.get("state") != "firing", a.get("activeAt") or ""))
    total = len(selected)

    alerts: list[ActiveAlert] = []
    for item in selected[:limit]:
        labels = dict(item.get("labels", {}))
        annotations = item.get("annotations", {})
        active_at = item.get("activeAt")
        active_for = None
        if active_at:
            try:
                active_for = round(now - parse_time(active_at), 1)
            except ValueError:
                active_for = None
        alerts.append(
            ActiveAlert(
                name=labels.pop("alertname", "unknown"),
                state=item.get("state", "unknown"),
                severity=labels.pop("severity", None),
                service=labels.get("service_name"),
                active_since=active_at,
                active_for_seconds=active_for,
                value=round_sig(_to_float(item["value"])) if item.get("value") else None,
                summary=annotations.get("summary"),
                description=annotations.get("description"),
                labels=labels,
            )
        )

    note = None
    if total == 0:
        note = "Nothing is alerting." if state is None else f"No alert is in state {state!r}."
    return AlertsResult(
        state_filter=state,
        alerts=alerts,
        alerts_returned=len(alerts),
        alerts_total=total,
        truncated=total > len(alerts),
        note=note,
    )
