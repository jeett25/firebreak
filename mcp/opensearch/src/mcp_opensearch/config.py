"""Settings, all from the environment, read once at import."""

import os

# Internal compose name. The MCP server is never exposed through Caddy, and OpenSearch's own
# port 9200 is not published to the host at all.
OPENSEARCH_URL = os.environ.get("OPENSEARCH_URL", "http://opensearch:9200").rstrip("/")

# The OTel collector writes one index per day (`otel-logs-2026-12-23`). Always query the pattern:
# an incident that straddles midnight lives in two indices, and a hard-coded day is empty tomorrow.
LOG_INDEX_PATTERN = os.environ.get("LOG_INDEX_PATTERN", "otel-logs-*")

# OpenSearch lives in the `lab` profile, so it is often simply absent, and a timeout is what the
# agent gets told. Measured on this laptop on 2026-12-23 with the whole demo running: a warm
# `terms` aggregation over ~14.7k documents answered in 5.5s, the same aggregation with its three
# sub-filters in 26.5s, and a bare `match_all` count in 17.9s -- the node has a 400 MB heap in a
# 1 GiB container and spends most of its time in GC. The first version of this file assumed 0.8s
# and set 15s, which turned every aggregation into a false "the lab may not be running". 30s is a
# long wait for an agent step, but a slow truth beats a fast lie; override it per environment.
REQUEST_TIMEOUT_SECONDS = float(os.environ.get("OPENSEARCH_TIMEOUT_SECONDS", "30"))

# /health must answer faster than the compose healthcheck's own 3s timeout, and it reports upstream
# state as information. So the reachability probe gets its own much shorter budget: a starved
# OpenSearch must make `opensearch_reachable: false` appear, not make this container unhealthy.
HEALTH_PROBE_TIMEOUT_SECONDS = float(os.environ.get("OPENSEARCH_HEALTH_TIMEOUT_SECONDS", "1.5"))

HOST = os.environ.get("MCP_HOST", "0.0.0.0")  # noqa: S104 - container-internal only
PORT = int(os.environ.get("MCP_PORT", "9003"))

# A search string longer than this is a sign of a confused agent pasting a stack trace in, not a
# real query. OpenSearch would accept it and match nothing.
MAX_QUERY_LENGTH = 500

# A ceiling, not a routine cut. Measured over the newest 100 lines on 2026-12-23: the longest
# `body` was 314 characters (a frontend-proxy access line) and the median was 54, so this cap
# normally does not fire at all. It is here for `attributes.exception.message`, which carries whole
# gRPC errors and stack frames, and for the day a service logs a 3 kB trace into `body`: an SRE
# needs the first line and the exception type, not 90% of the tokens for 10% of the signal.
MAX_BODY_CHARS = 400
