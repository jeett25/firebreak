"""Turning an MCP tool's structured answer into one of the shapes the UI can draw.

The investigation panel renders six result shapes -- series, scalar, table, logs, json,
citations -- and falls back to pretty-printed JSON for anything else. This module decides
which one a given tool answer is, by looking at the keys rather than by a table of tool
names, so a new tool on an existing server is drawn sensibly without being registered here.

It is pure, and it is deliberately lossy: the panel shows a preview, and the full structured
content stays in `run_events` for anyone who wants it. Nothing here is shown to a model, so
no amount of strange content in a log line can do anything but look odd on a chart.
"""

from __future__ import annotations

from typing import Any

MAX_POINTS = 40
MAX_LOG_LINES = 6
MAX_COLUMNS = 6
# Enough rows to answer "what did it find", not enough to be a data dump. Which three
# services are alerting is the blast radius; fifty trace ids are noise. The full count
# always travels with them, so a truncated table says so.
MAX_ROWS = 5
# Cells are rendered in a narrow panel, so a long one is cut here rather than by CSS --
# the reader can open the raw result if they need the whole value.
MAX_CELL_CHARS = 60


def _note(payload: dict[str, Any]) -> str:
    note = payload.get("note")
    return str(note) if note else ""


def _counted(payload: dict[str, Any], key: str, rows: list[Any]) -> tuple[int, str]:
    """Row count and a sentence about capping, using the server's own *_total fields."""
    total = payload.get(f"{key}_total")
    returned = payload.get(f"{key}_returned", len(rows))
    extra = ""
    if isinstance(total, int) and total > returned:
        extra = f"{returned} of {total} shown."
    return int(total if isinstance(total, int) else returned), extra


def _joined(*parts: str) -> str:
    return " ".join(p for p in parts if p).strip()


def shape_result(payload: Any) -> dict[str, Any]:
    """The `result` field of a `tool_call` event."""
    if not isinstance(payload, dict):
        return {"kind": "json", "value": payload, "note": ""}

    # Logs: a list of lines each carrying a message.
    lines = payload.get("lines")
    if isinstance(lines, list) and lines and isinstance(lines[0], dict) and "message" in lines[0]:
        rendered = []
        for line in lines[:MAX_LOG_LINES]:
            stamp = str(line.get("time", ""))[11:19]
            level = str(line.get("level") or "").upper()
            service = str(line.get("service") or "")
            repeated = line.get("repeated")
            suffix = f"  (x{repeated})" if isinstance(repeated, int) and repeated > 1 else ""
            rendered.append(
                _joined(stamp, service, level, str(line.get("message", "")))[:400] + suffix
            )
        _, capped = _counted(payload, "lines", lines)
        scanned = payload.get("hits_scanned")
        extra = f"{scanned} lines scanned." if isinstance(scanned, int) else ""
        return {
            "kind": "logs",
            "lines": rendered,
            "note": _joined(_note(payload), capped, extra),
        }

    series = payload.get("series")
    if isinstance(series, list) and series and isinstance(series[0], dict):
        # Range query: each series is described by its shape, with evenly spaced samples.
        with_samples = [s for s in series if s.get("samples")]
        if with_samples:
            # The series that peaked highest, because that is the one the agent is looking at.
            top = max(with_samples, key=lambda s: s.get("max", 0) or 0)
            points = [float(sample.get("v", 0)) for sample in top.get("samples", [])[:MAX_POINTS]]
            total, capped = _counted(payload, "series", series)
            label = top.get("metric") or ", ".join(
                f"{k}={v}" for k, v in sorted((top.get("labels") or {}).items())
            )
            direction = top.get("direction", "")
            peak_at = str(top.get("peak_at", ""))[11:19]
            return {
                "kind": "series",
                "unit": "",
                "points": points,
                "note": _joined(
                    f"{label}." if label else "",
                    f"{direction}, peak at {peak_at}Z." if direction else "",
                    f"{total} series matched." if total > 1 else "",
                    capped,
                    _note(payload),
                ),
            }
        # Instant query: one value a series.
        if len(series) == 1 and "value" in series[0]:
            only = series[0]
            label = only.get("metric") or ", ".join(
                f"{k}={v}" for k, v in sorted((only.get("labels") or {}).items())
            )
            return {
                "kind": "scalar",
                "unit": "",
                "value": float(only.get("value", 0)),
                "note": _joined(f"{label}." if label else "", _note(payload)),
            }

    # Anything else that is a list of records becomes a table: alerts, changes, traces,
    # services, flags. The columns are the record's own keys, scalar ones first.
    for key, value in payload.items():
        if not isinstance(value, list) or not value or not isinstance(value[0], dict):
            continue
        first = value[0]
        columns = [
            name
            for name, cell in first.items()
            if not isinstance(cell, dict | list) and cell is not None
        ][:MAX_COLUMNS]
        if not columns:
            continue
        total, capped = _counted(payload, key, value)
        return {
            "kind": "table",
            "columns": columns,
            # The rows themselves, not just their shape. Sending only the column names and
            # a count was a deliberate choice against dumping fifty trace ids -- but it
            # meant that "3 firing alerts" arrived on screen as the word "3", when which
            # three is the whole answer. Capped instead.
            "rows": [[_cell(row.get(name)) for name in columns] for row in value[:MAX_ROWS]],
            "rowCount": total,
            "note": _joined(_note(payload), capped),
        }

    return {"kind": "json", "value": payload, "note": _note(payload)}


def _cell(value: Any) -> str:
    """One table cell as a short string. Never a dict or a list: those are the columns we
    filtered out, and a stringified dict in a narrow column helps nobody."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        text = f"{value:.4g}"
    else:
        text = str(value)
    return text if len(text) <= MAX_CELL_CHARS else text[: MAX_CELL_CHARS - 1] + "\u2026"


def describe_args(args: dict[str, Any]) -> str:
    """The `query` line shown under a tool call: what the agent actually asked for."""
    if not args:
        return ""
    parts = []
    for name, value in args.items():
        if value in (None, "", [], {}):
            continue
        rendered = value if isinstance(value, str) else repr(value)
        parts.append(f"{name}={rendered}")
    return " ".join(parts)[:1000]
