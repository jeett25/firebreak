"""Turn the times an LLM writes into Unix timestamps.

Agents are unreliable at absolute timestamps: asked for "the last 15 minutes" they will produce a
plausible-looking ISO string in the wrong hour, or the wrong year, and Prometheus will answer it
without complaint. Every time argument on this server therefore accepts a relative form, and the
tool descriptions push the agent towards it.

Accepted:
    "now", "" or None     -> the server's clock
    "now-15m", "-15m"     -> 15 minutes before now
    "now+30s"             -> 30 seconds after now (rarely useful, accepted for symmetry)
    "1766500000"          -> Unix seconds
    "2026-12-23T10:00:00Z" or "2026-12-23 10:00:00+00:00" -> absolute
Units: s, m, h, d, w.
"""

import re
from datetime import UTC, datetime

_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
_RELATIVE = re.compile(r"^(?:now)?\s*(?P<sign>[-+])\s*(?P<amount>\d+)\s*(?P<unit>[smhdw])$", re.I)


class TimeParseError(ValueError):
    """The value is not a time this server understands."""


def parse_time(value: str | float | None, *, now: float | None = None) -> float:
    """Return Unix seconds. `now` is injectable so the behaviour is testable without a clock."""
    current = now if now is not None else datetime.now(UTC).timestamp()

    if value is None:
        return current
    if isinstance(value, int | float):
        return float(value)

    text = value.strip()
    if text == "" or text.lower() == "now":
        return current

    if match := _RELATIVE.match(text):
        delta = int(match["amount"]) * _UNITS[match["unit"].lower()]
        return current - delta if match["sign"] == "-" else current + delta

    try:
        return float(text)
    except ValueError:
        pass

    # fromisoformat in 3.12 handles "Z" and space-separated forms.
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise TimeParseError(
            f"could not read {value!r} as a time. Use 'now', a relative value such as 'now-15m', "
            "Unix seconds, or an ISO-8601 timestamp."
        ) from exc
    if parsed.tzinfo is None:
        # No timezone means we have to guess, and guessing wrong moves the window by hours.
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.timestamp()


def parse_duration(value: str | float, *, field: str = "duration") -> float:
    """Return seconds for "5m", "30s", "2h", or a bare number of seconds."""
    if isinstance(value, int | float):
        return float(value)
    text = value.strip().lower()
    if match := re.fullmatch(r"(?P<amount>\d+(?:\.\d+)?)\s*(?P<unit>[smhdw])", text):
        return float(match["amount"]) * _UNITS[match["unit"]]
    try:
        return float(text)
    except ValueError as exc:
        raise TimeParseError(
            f"could not read {value!r} as a {field}. Use a form such as '30s', '5m' or '1h'."
        ) from exc


def to_iso(timestamp: float) -> str:
    """A readable timestamp for the model to quote in a finding."""
    return datetime.fromtimestamp(timestamp, UTC).isoformat(timespec="seconds")
