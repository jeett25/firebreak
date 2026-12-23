"""Settings, all from the environment, read once at import."""

import os

# Internal compose name. The MCP server is never exposed through Caddy.
PROMETHEUS_URL = os.environ.get("PROMETHEUS_URL", "http://prometheus:9090").rstrip("/")

# Prometheus is in the `lab` profile, so it is often simply absent. A short timeout means the
# agent gets a clear failure fast instead of stalling a graph node.
REQUEST_TIMEOUT_SECONDS = float(os.environ.get("PROMETHEUS_TIMEOUT_SECONDS", "10"))

HOST = os.environ.get("MCP_HOST", "0.0.0.0")  # noqa: S104 - container-internal only
PORT = int(os.environ.get("MCP_PORT", "9001"))

# A PromQL expression longer than this is a sign of a confused agent, not a real query.
MAX_EXPR_LENGTH = 2000
