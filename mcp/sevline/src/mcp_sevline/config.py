"""Settings, all from the environment, read once at import."""

import os

# Internal compose name. Sevline's API is reached container-to-container; the agent never
# goes through Caddy, and Caddy has no route to this server either.
SEVLINE_URL = os.environ.get("SEVLINE_URL", "http://sevline-api:4000").rstrip("/")

# A service token issued by `make token`. It carries the `agent` role, which is what pins this
# server's blast radius: even if a bug here asked for a forbidden route, Sevline would refuse it.
# Read from the environment only, never written to a file or a log.
SEVLINE_SERVICE_TOKEN = os.environ.get("SEVLINE_SERVICE_TOKEN", "")

# Sevline is a dependency of this container (`depends_on: service_healthy`), so unlike the
# telemetry servers it should always be up. 20s rather than the 10s the telemetry servers use:
# GET /api/incidents/:id loads the whole timeline and populates every actor, and on a laptop
# running the OTel demo as well, that measurably took longer than 10s under load.
REQUEST_TIMEOUT_SECONDS = float(os.environ.get("SEVLINE_TIMEOUT_SECONDS", "20"))

# `/health` gets its own, much shorter budget. It must never share REQUEST_TIMEOUT_SECONDS: compose
# allows the whole healthcheck 15s, so a 20s probe against a slow Sevline would mark this container
# unhealthy -- and `firebreak` has `depends_on: service_healthy` on it, so that would block the
# stack while this server was answering tool calls perfectly well. A slow answer is reported as
# unreachable rather than waited for.
HEALTH_PROBE_TIMEOUT_SECONDS = float(os.environ.get("SEVLINE_HEALTH_TIMEOUT_SECONDS", "2"))

HOST = os.environ.get("MCP_HOST", "0.0.0.0")  # noqa: S104 - container-internal only
PORT = int(os.environ.get("MCP_PORT", "9005"))

# Caps on what comes back. An incident's timeline grows for the life of the incident, and the
# agent re-reads the incident on every step of its run, so an uncapped read is paid for repeatedly.
MAX_FINDINGS = 12
MAX_TIMELINE_EVENTS = 8
MAX_INCIDENTS = 20
MAX_ACTIONS = 10

# Long free text is trimmed rather than dropped: the agent wrote most of it itself and only
# needs enough to recognise it.
MAX_TEXT_CHARS = 600
MAX_EVENT_BODY_CHARS = 200
