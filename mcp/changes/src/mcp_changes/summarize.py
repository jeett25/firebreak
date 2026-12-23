"""Turn rows and flag JSON into something small enough to put in a prompt.

Pure functions over plain data: no database, no file and no clock (the clock is passed in), so
every one of them can be exercised with two literals. `diff_flags` is the most important function
in this server -- it is what decides that a change happened at all -- and keeping it pure is why
it can be checked without a Postgres, a container or a flagd.

The caps are the point. The flag file has 22 flags and the change log grows forever; an agent
asked to investigate must not be handed either in full. Every cap is reported, because a silent
truncation is how an agent concludes "nothing changed before the incident" when something did.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .config import KIND_FLAG_BASELINE
from .models import (
    ChangeEvent,
    FlagHistoryResult,
    FlagLastChange,
    FlagState,
    FlagStateResult,
    RecentChangesResult,
    VariantValue,
)
from .timeparse import to_iso

# Variant values that mean "no fault injected". A flag at one of these is the healthy state.
_OFF_VALUES: tuple[Any, ...] = (False, 0, 0.0, "", "off", "OFF")
_MAX_DETAIL_CHARS = 400


@dataclass(frozen=True)
class FlagDelta:
    """One flag that moved between two snapshots. `previous` is None the first time it is seen."""

    key: str
    previous: str | None
    new: str | None


def diff_flags(previous: dict[str, str], current: dict[str, str]) -> list[FlagDelta]:
    """Compare two `flag -> defaultVariant` maps and return what moved, in a stable order.

    Pure, and the whole definition of "a change" in this server: a flag whose active variant
    differs from the last one recorded. A flag appearing for the first time comes back with
    `previous=None` (the caller records that as a baseline, not as a change); a flag that
    disappeared comes back with `new=None`, which is a real change to the target system.
    """
    deltas: list[FlagDelta] = []
    for key in sorted(set(previous) | set(current)):
        before = previous.get(key)
        after = current.get(key)
        if before != after:
            deltas.append(FlagDelta(key=key, previous=before, new=after))
    return deltas


def _iso(value: datetime | float | str) -> str:
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, int | float):
        return to_iso(float(value))
    return str(value)


def _epoch(value: datetime | float) -> float:
    return value.timestamp() if isinstance(value, datetime) else float(value)


def _clip_detail(detail: Any) -> dict[str, Any]:
    """Tool output is untrusted data, and it is also paid for by the token. Keep it short."""
    if not isinstance(detail, dict):
        return {}
    clipped: dict[str, Any] = {}
    for key, value in detail.items():
        clipped[key] = value[:_MAX_DETAIL_CHARS] if isinstance(value, str) else value
    return clipped


def _summary_line(row: dict[str, Any]) -> str:
    target = row.get("target", "?")
    before, after = row.get("previous_value"), row.get("new_value")
    if row.get("kind") == KIND_FLAG_BASELINE:
        return f"{row.get('source', '?')} {target}: first seen at {after!r} (no change)"
    if after is None:
        return f"{row.get('source', '?')} {target}: removed (was {before!r})"
    return f"{row.get('source', '?')} {target}: {before!r} -> {after!r}"


def change_event(row: dict[str, Any], *, window_end: float) -> ChangeEvent:
    """One database row as the model sees it."""
    occurred = _epoch(row["occurred_at"])
    return ChangeEvent(
        id=int(row["id"]),
        occurred_at=_iso(row["occurred_at"]),
        seconds_before_window_end=round(window_end - occurred, 1),
        source=row.get("source", "unknown"),
        kind=row.get("kind", "unknown"),
        target=row.get("target", "unknown"),
        previous_value=row.get("previous_value"),
        new_value=row.get("new_value"),
        summary=_summary_line(row),
        detail=_clip_detail(row.get("detail")),
    )


def summarize_changes(
    rows: list[dict[str, Any]],
    *,
    total: int,
    window_start: float,
    window_end: float,
    filters: dict[str, str],
    baselines_excluded: bool = False,
) -> RecentChangesResult:
    changes = [change_event(row, window_end=window_end) for row in rows]
    real = [c for c in changes if c.kind != KIND_FLAG_BASELINE]

    note: str | None = None
    if total == 0:
        note = (
            "Nothing changed in this window. Either nothing changed, or the change happened "
            "outside it -- widen `within`, or check `flag_state` for what is active now. This "
            "server only knows about changes made after it first started."
        )
        if baselines_excluded:
            note += (
                " Baseline records (the values first observed at startup) were excluded; pass "
                "include_baseline=true to see them."
            )
    elif not real:
        note = (
            "Only baseline rows here: these are the values this server first observed, not "
            "changes. Nothing actually moved in this window."
        )
    elif total > len(changes):
        note = (
            f"{total} changes matched; showing the {len(changes)} most recent. Narrow the window "
            "or pass `target` to see the rest."
        )
    return RecentChangesResult(
        window_start=to_iso(window_start),
        window_end=to_iso(window_end),
        filters=filters,
        changes=changes,
        changes_returned=len(changes),
        changes_total=total,
        truncated=total > len(changes),
        note=note,
    )


def summarize_history(
    rows: list[dict[str, Any]],
    *,
    total: int,
    flag: str | None,
    window_start: float,
    window_end: float,
) -> FlagHistoryResult:
    changes = [change_event(row, window_end=window_end) for row in rows]
    note: str | None = None
    if total == 0:
        note = (
            f"No recorded change for {flag!r} in this window."
            if flag
            else "No flag changed in this window."
        ) + " This server only records flag changes made while it was running."
    elif total > len(changes):
        note = f"{total} rows matched; showing the {len(changes)} most recent."
    return FlagHistoryResult(
        flag=flag,
        window_start=to_iso(window_start),
        window_end=to_iso(window_end),
        changes=changes,
        changes_returned=len(changes),
        changes_total=total,
        truncated=total > len(changes),
        note=note,
    )


def _variant_value(flag: dict[str, Any], variant: str) -> VariantValue:
    value = flag.get("variants", {}).get(variant)
    if isinstance(value, bool | int | float | str) or value is None:
        return value
    return str(value)  # an object or list variant: stringify rather than blow up the schema


def _is_off(variant: str, value: VariantValue) -> bool:
    return value in _OFF_VALUES or variant.lower() == "off"


def summarize_flag_state(
    flags: dict[str, dict[str, Any]],
    last_changes: dict[str, dict[str, Any]],
    *,
    flag_file: str,
    modified_at: float,
    pattern: str | None,
    active_only: bool,
    limit: int,
    now: float,
) -> FlagStateResult:
    """The live file joined onto what the change log knows, capped and ordered by usefulness."""
    states: list[FlagState] = []
    for key, flag in flags.items():
        variant = str(flag.get("defaultVariant", ""))
        value = _variant_value(flag, variant)
        record = last_changes.get(key)
        last = None
        if record is not None:
            occurred = _epoch(record["occurred_at"])
            last = FlagLastChange(
                at=_iso(record["occurred_at"]),
                seconds_ago=round(now - occurred, 1),
                kind=record.get("kind", "unknown"),
                previous_value=record.get("previous_value"),
                new_value=record.get("new_value"),
            )
        description = flag.get("description")
        states.append(
            FlagState(
                key=key,
                variant=variant,
                value=value,
                enabled=str(flag.get("state", "ENABLED")).upper() == "ENABLED",
                is_off=_is_off(variant, value),
                description=description[:_MAX_DETAIL_CHARS]
                if isinstance(description, str)
                else None,
                variants={
                    name: _variant_value(flag, name) for name in flag.get("variants", {}) or {}
                },
                last_change=last,
            )
        )

    active_count = sum(1 for state in states if not state.is_off)

    matched = states
    if pattern:
        needle = pattern.lower()
        matched = [state for state in matched if needle in state.key.lower()]
    if active_only:
        matched = [state for state in matched if not state.is_off]

    # Active flags first: a flag that is on is the whole answer to "what is broken". After that,
    # most recently changed, then alphabetical, so the cap drops the dullest flags.
    matched.sort(
        key=lambda state: (
            state.is_off,
            state.last_change.seconds_ago if state.last_change else float("inf"),
            state.key,
        )
    )
    shown = matched[:limit]

    note: str | None = None
    if not matched:
        note = (
            f"No flag name contains {pattern!r}."
            if pattern
            else "No flag is active: every flag is off, so no fault is injected right now."
        )
    elif active_only and active_count == 0:
        note = "No flag is active: no fault is injected right now."
    elif len(matched) > len(shown):
        note = f"{len(matched)} flags matched; showing {len(shown)}. Pass `pattern` to narrow."
    elif active_count:
        note = (
            f"{active_count} flag(s) are NOT off. In this lab an active flag IS the injected "
            "fault, so check flag_history for when it was turned on."
        )
    return FlagStateResult(
        flag_file=flag_file,
        file_modified_at=to_iso(modified_at),
        flags=shown,
        flags_returned=len(shown),
        flags_total=len(matched),
        active_count=active_count,
        truncated=len(matched) > len(shown),
        note=note,
    )
