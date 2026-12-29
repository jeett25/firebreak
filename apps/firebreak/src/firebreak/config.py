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


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    # "false"/"0"/"no"/"off" all mean off. Anything else set deliberately means on, because a
    # typo that silently reads as off is the worse failure for a switch that gates spending.
    return raw not in {"false", "0", "no", "off"}


# --- stores and services ---------------------------------------------------------------

DATABASE_URL = _str("DATABASE_URL")
REDIS_URL = _str("REDIS_URL", "redis://redis:6379/0")
SEVLINE_URL = _str("SEVLINE_URL", "http://sevline-api:4000")
SEVLINE_SERVICE_TOKEN = _str("SEVLINE_SERVICE_TOKEN")
WEBHOOK_SECRET = _str("WEBHOOK_SECRET")

# The remediation service, over A2A. Empty means Firebreak can investigate and propose but
# never execute: proposals are still recorded in Sevline and the run escalates after the
# approval rather than acting on it. That degradation is deliberate -- an incident responder
# with a diagnosis and no automation is in a far better place than one with neither.
REMEDIATION_A2A_URL = _str("REMEDIATION_A2A_URL")
# One skill call. Verification is the long one: a 90s settle plus a 300s window, and the
# client has to outlast it or it would report "did not finish" on a verification that did.
REMEDIATION_TIMEOUT_SECONDS = _float("REMEDIATION_TIMEOUT_SECONDS", 480.0)
# The dry run reads a file and inspects a container; it should be quick or it is broken.
REMEDIATION_DRY_RUN_TIMEOUT_SECONDS = _float("REMEDIATION_DRY_RUN_TIMEOUT_SECONDS", 60.0)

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
# The postmortem is prose written once, after the incident, from a long prompt. It gets the
# larger model by default: this is the output a human reads in full and edits under their own
# name, and it is one call per incident rather than one per specialist per run.
POSTMORTEM_MODEL = _str("POSTMORTEM_MODEL", COMMANDER_MODEL)
# The single-agent baseline (PROJECT.md section 8.4). One model does every phase, because the
# thing being measured is the architecture -- the division of labour and the parallel fan-out
# -- and a baseline that borrowed the Commander's model for its synthesis would be measuring
# two differences at once.
BASELINE_MODEL = _str("BASELINE_MODEL", COMMANDER_MODEL)
LLM_TEMPERATURE = _float("LLM_TEMPERATURE", 0.0)
# Groq's free tier allows 8,000 tokens a minute, counted per organisation. One specialist's
# two phases are a few thousand tokens, so three running at once burst straight through it.
# Serialising the *requests* while keeping the specialists parallel is the trade that works:
# the fan-out still overlaps all the tool I/O, which is where the wall-clock saving is, and
# only the model calls queue.
LLM_MAX_CONCURRENCY = _int("LLM_MAX_CONCURRENCY", 1)
# Retries are cheap now that the wait comes from the provider's own "try again in Xs".
LLM_MAX_RETRIES = _int("LLM_MAX_RETRIES", 6)
# Tokens per minute the whole process may spend, 0 to not pace at all. The free Groq tier
# allows 8,000 per model per minute, which four specialist prompts cross inside one minute
# however carefully the calls are serialised -- see `TokenPacer`. Leave headroom: the estimate
# that gates a call is made before the provider has counted anything.
LLM_TPM_BUDGET = _int("LLM_TPM_BUDGET", 0)
# Models to fall back to, in order, when the one in use has spent its *daily* allowance.
# Empty disables failover entirely, which is the right default: switching models mid-run
# changes what a measurement means, so an eval must opt in rather than discover it afterwards.
LLM_FALLBACK_MODELS = [
    name.strip() for name in _str("LLM_FALLBACK_MODELS", "").split(",") if name.strip()
]
# How long a model stays marked spent once a per-day limit has been seen. The provider states
# the real reset in the 429 when it can, and that is preferred; this is the fallback.
LLM_SPENT_COOLDOWN_SECONDS = _int("LLM_SPENT_COOLDOWN_SECONDS", 3600)

# A second provider, so failover can cross providers and not just models. Groq's limits are per
# organization, so once its day is spent every Groq model is spent with it and a chain made only
# of Groq models has nowhere left to go. Google's are per project, which makes it a genuinely
# independent allowance. Name a fallback `google:<model>` to use it.
GOOGLE_API_KEY = _str("GOOGLE_API_KEY")

# One fault often trips alerts in several services at once: a flag that breaks `payment` also
# breaks `checkout`, because checkout calls it. Alertmanager groups by alert name and service, so
# each one arrives as its own group and used to open its own full investigation -- two agents
# reaching the same conclusion about the same outage, at twice the cost. When this is on, an alert
# whose service is a dependency-graph neighbour of a service already under investigation joins
# that run instead. Off restores the strict per-groupKey behaviour PROJECT.md 8.2 describes.
ALERT_CORRELATION = _bool("ALERT_CORRELATION", True)
# How far back to look for the run to join. Beyond this an alert on a neighbour is treated as a
# new outage, which is the safer reading: unrelated things do break in the same hour.
ALERT_CORRELATION_WINDOW_SECONDS = _int("ALERT_CORRELATION_WINDOW_SECONDS", 900)
# Which services may *open* an investigation. Empty (the default) means every service may, which
# is the only sane behaviour for a deployment. It is set during a measured eval run, because the
# lab emits background alerts with every fault flag off -- `recommendation`, `shipping` and
# `checkout` all fired during a quiet period -- and each one costs a full investigation out of a
# free tier's daily allowance. It gates *opening* a run only: an alert on any service still joins
# a run that is already open, so correlation and the evidence it gathers are unaffected.
INTAKE_SERVICE_ALLOWLIST = frozenset(
    name.strip() for name in _str("INTAKE_SERVICE_ALLOWLIST", "").split(",") if name.strip()
)
LLM_TIMEOUT_SECONDS = _float("LLM_TIMEOUT_SECONDS", 90.0)

# USD per million tokens, from console.groq.com/docs/models. Prices move; they are env
# overridable so a stale table never silently misreports a run's cost.

# Retrieval. Both models are local (fastembed, ONNX). The embedding model's dimension is baked
# into the knowledge_chunks column type, so changing EMBEDDING_MODEL to one with a different
# dimension needs a migration, not just an env change.
# Where the runbooks and the service catalog live, inside the container.
KNOWLEDGE_ROOT = _str("KNOWLEDGE_ROOT", "/app/knowledge")
EMBEDDING_MODEL = _str("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
RERANK_MODEL = _str("RERANK_MODEL", "Xenova/ms-marco-MiniLM-L-6-v2")
# How many candidates each arm of the hybrid search returns before fusion.
RETRIEVAL_CANDIDATES = _int("RETRIEVAL_CANDIDATES", 20)
# How many survive reranking and reach the agent.
RETRIEVAL_TOP_K = _int("RETRIEVAL_TOP_K", 5)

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
# `replay`: serve recorded runs and take no live action. Intake does not start, the
# Alertmanager endpoint refuses, and the remediation client refuses to execute -- so the
# public demo cannot be made to touch a real system by anybody who finds it.
REPLAY_MODE = DEMO_MODE.lower() == "replay"

# Cassettes: `off`, `record` (call the real tool servers and write what they said) or `replay`
# (answer from the file and never open a socket). Set per eval run, not in a deployment.
CASSETTE_MODE = os.getenv("CASSETTE_MODE", "off").strip().lower()
CASSETTE_PATH = os.getenv("CASSETTE_PATH", "/app/evals/cassettes/default.json")
# Where the eval runner's reports are read from. Absent on a deployment that has never run
# the suite, which `/agent/evals/latest` reports rather than failing on.
EVAL_RESULTS_DIR = os.getenv("EVAL_RESULTS_DIR", "/app/evals/results")
# Which graph a new run gets: `multi` (Commander plus specialists) or `single` (the baseline).
GRAPH_VARIANT = _str("GRAPH_VARIANT", "multi")
# The baseline's tool budget. It has every tool the four specialists have between them and one
# turn to use them, so it gets their combined allowance rather than one specialist's -- a
# baseline starved of tool calls would lose for the wrong reason.
BASELINE_MAX_TOOL_CALLS = _int("BASELINE_MAX_TOOL_CALLS", 10)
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

# --- approvals -------------------------------------------------------------------------

# How long a tier 2 proposal may sit unanswered before the run gives up on it. Past this the
# sweeper expires the ActionRequest and escalates, because a paused run that waits for ever is
# indistinguishable from a run that died -- and the responder cannot tell which.
#
# Two hours: long enough to survive a handover, short enough that the answer arrives while the
# evidence is still true. An action approved six hours after it was proposed would be executed
# against a system that has moved on.
ACTION_EXPIRY_SECONDS = _int("ACTION_EXPIRY_SECONDS", 7200)
# How often the sweeper looks. Cheap: one indexed query.
APPROVAL_SWEEP_SECONDS = _int("APPROVAL_SWEEP_SECONDS", 120)
# How many times a run may re-plan after a rejection before it escalates. One: a responder who
# rejected the first fix is telling the Commander something, and it is worth one more attempt
# with that reason in front of it -- but a second rejection means the disagreement is not
# about the detail, and a third proposal would be the agent arguing.
MAX_REPLANS_AFTER_REJECTION = _int("MAX_REPLANS_AFTER_REJECTION", 1)
# Whether verification failure asks remediation to revert. Off only for an eval that wants to
# observe the failed state.
UNDO_ON_FAILED_VERIFICATION = _str("UNDO_ON_FAILED_VERIFICATION", "1") != "0"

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
