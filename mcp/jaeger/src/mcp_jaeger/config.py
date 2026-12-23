"""Settings, all from the environment, read once at import."""

import os

# Internal compose name, including the base path. Jaeger 2.x serves its query API under
# /jaeger/ui (the otel-demo sets that so the UI can live behind the demo's proxy), and only the
# v3 API lives there -- the old v1 /api/traces paths are gone in 2.x and return 404.
JAEGER_URL = os.environ.get("JAEGER_URL", "http://jaeger:16686/jaeger/ui").rstrip("/")

# Jaeger is in the `lab` profile, so it is often simply absent: a short timeout means the agent
# gets a clear failure fast instead of stalling a graph node. It is longer than the Prometheus
# server's 10s because a trace search genuinely moves megabytes of OTLP JSON over this hop.
REQUEST_TIMEOUT_SECONDS = float(os.environ.get("JAEGER_TIMEOUT_SECONDS", "25"))

# The budget for the opt-in `GET /health?probe=1` check only. Plain /health does no upstream I/O
# at all -- the compose healthcheck allows the whole request three seconds. See
# JaegerClient.probe().
HEALTH_PROBE_TIMEOUT_SECONDS = float(os.environ.get("JAEGER_HEALTH_TIMEOUT_SECONDS", "3"))

HOST = os.environ.get("MCP_HOST", "0.0.0.0")  # noqa: S104 - container-internal only
PORT = int(os.environ.get("MCP_PORT", "9002"))

# How many traces we ask Jaeger for behind one `search_traces` call. The agent's `limit` caps what
# comes back; this caps what we are willing to download and parse, because 400 traces of one
# service measured 12.4 MB.
MAX_UPSTREAM_TRACES = 60

# A span tree wider than this is not read by any model, it is skimmed. 30 spans of an 85-span
# checkout trace is about 10 KB of JSON; the whole trace raw is 95 KB. See summarize.py.
MAX_SPANS_IN_TREE = 30
