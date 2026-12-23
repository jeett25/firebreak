"""Every environment variable this service reads, in one place.

Read once at import so a missing variable is a startup problem rather than a surprise
halfway through an incident. Nothing here reaches out to a network: `main.py` decides
what to do when a dependency is absent, and the service is required to start anyway so
that `/health` can report *why* it is degraded.
"""

import os
from dataclasses import dataclass, field


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    return float(raw) if raw else default


def _str(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


# --- stores and services ---------------------------------------------------------------

DATABASE_URL = _str("DATABASE_URL")
REDIS_URL = _str("REDIS_URL", "redis://redis:6379/0")
SEVLINE_URL = _str("SEVLINE_URL", "http://sevline-api:4000")
SEVLINE_SERVICE_TOKEN = _str("SEVLINE_SERVICE_TOKEN")
WEBHOOK_SECRET = _str("WEBHOOK_SECRET")

MCP_URLS: dict[str, str] = {
    name: url
    for name, url in {
        "mcp-prometheus": _str("MCP_PROMETHEUS_URL"),
        "mcp-jaeger": _str("MCP_JAEGER_URL"),
        "mcp-opensearch": _str("MCP_OPENSEARCH_URL"),
        "mcp-changes": _str("MCP_CHANGES_URL"),
        "mcp-sevline": _str("MCP_SEVLINE_URL"),
    }.items()
    if url
}

# --- models ----------------------------------------------------------------------------

LLM_PROVIDER = _str("LLM_PROVIDER", "groq")
GROQ_API_KEY = _str("GROQ_API_KEY")
# Groq's two production text models. 120b plans and synthesises, 20b runs the specialists:
# the specialists do the tool work, and a cheap model with a good tool description beats an
# expensive one reasoning about what the tool might mean.
COMMANDER_MODEL = _str("COMMANDER_MODEL", "openai/gpt-oss-120b")
SPECIALIST_MODEL = _str("SPECIALIST_MODEL", "openai/gpt-oss-20b")
LLM_TEMPERATURE = _float("LLM_TEMPERATURE", 0.0)
# Groq's free tier allows 8,000 tokens a minute, counted per organisation. One specialist's
# two phases are a few thousand tokens, so three running at once burst straight through it.
# Serialising the *requests* while keeping the specialists parallel is the trade that works:
# the fan-out still overlaps all the tool I/O, which is where the wall-clock saving is, and
# only the model calls queue.
LLM_MAX_CONCURRENCY = _int("LLM_MAX_CONCURRENCY", 1)
# Retries are cheap now that the wait comes from the provider's own "try again in Xs".
LLM_MAX_RETRIES = _int("LLM_MAX_RETRIES", 6)
LLM_TIMEOUT_SECONDS = _float("LLM_TIMEOUT_SECONDS", 90.0)

# USD per million tokens, from console.groq.com/docs/models. Prices move; they are env
# overridable so a stale table never silently misreports a run's cost.
# Format: "model=in_per_mtok:out_per_mtok,model=...".
_DEFAULT_PRICES = "openai/gpt-oss-120b=0.33:0.71,openai/gpt-oss-20b=0.17:0.36"


def _prices() -> dict[str, tuple[float, float]]:
    table: dict[str, tuple[float, float]] = {}
    for entry in _str("LLM_PRICES", _DEFAULT_PRICES).split(","):
        if "=" not in entry:
            continue
        model, _, rates = entry.partition("=")
        price_in, _, price_out = rates.partition(":")
        try:
            table[model.strip()] = (float(price_in), float(price_out))
        except ValueError:
            continue
    return table


LLM_PRICES = _prices()

# --- modes and budgets -----------------------------------------------------------------

DEMO_MODE = _str("DEMO_MODE", "live")
EVAL_MODE = _str("EVAL_MODE", "off")
RUN_COST_CAP_USD = _float("RUN_COST_CAP_USD", 2.0)
RUN_DEADLINE_SECONDS = _float("RUN_DEADLINE_SECONDS", 600.0)
# Per specialist. Each MCP call returns a condensed page of telemetry, so four is enough to
# measure a ratio, confirm its onset and check one dependency -- and few enough that a
# looping agent is stopped rather than merely noticed. Four rather than six because every
# result stays in the transcript, and the transcript is charged against an 8,000 token minute.
AGENT_MAX_TOOL_CALLS = _int("AGENT_MAX_TOOL_CALLS", 4)
MCP_TOOL_TIMEOUT_SECONDS = _float("MCP_TOOL_TIMEOUT_SECONDS", 60.0)

# --- intake ----------------------------------------------------------------------------

ALERT_STREAM = _str("ALERT_STREAM", "alerts")
ALERT_GROUP = _str("ALERT_GROUP", "firebreak")
# An identical alert (same fingerprint, same start) seen again inside this window is a
# re-notification, not news.
GROUPING_WINDOW_SECONDS = _int("GROUPING_WINDOW_SECONDS", 600)
# How many investigations may be under way at once. The rest queue, in arrival order.
#
# A cap rather than none, because the model budget is shared: three runs sharing an 8,000
# token minute all crawl and can all pass their deadline, where two finishing and one waiting
# produces two answers. Raise it with the rate limit.
MAX_CONCURRENT_RUNS = _int("MAX_CONCURRENT_RUNS", 2)

# Set to "0" to run the API without consuming alerts, which is what the tests and the
# one-shot CLI do.
INTAKE_ENABLED = _str("INTAKE_ENABLED", "1") != "0"
OUTBOX_ENABLED = _str("OUTBOX_ENABLED", "1") != "0"

# --- tracing ---------------------------------------------------------------------------

LANGSMITH_API_KEY = _str("LANGSMITH_API_KEY")
LANGSMITH_PROJECT = _str("LANGSMITH_PROJECT", "firebreak")
OTEL_EXPORTER_OTLP_ENDPOINT = _str("OTEL_EXPORTER_OTLP_ENDPOINT")
SERVICE_NAME = _str("OTEL_SERVICE_NAME", "firebreak")


@dataclass(frozen=True)
class Budget:
    """What one run is allowed to spend before it has to escalate with what it has."""

    cost_cap_usd: float = RUN_COST_CAP_USD
    deadline_seconds: float = RUN_DEADLINE_SECONDS
    max_tool_calls_per_agent: int = AGENT_MAX_TOOL_CALLS
    models: dict[str, str] = field(
        default_factory=lambda: {"commander": COMMANDER_MODEL, "specialist": SPECIALIST_MODEL}
    )
