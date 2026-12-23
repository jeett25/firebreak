"""Settings, all from the environment, read once at import."""

import os

# Postgres holds the change log. Compose passes the full URL so the password never lives in code.
DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://firebreak:firebreak@postgres:5432/firebreak"
)

# The same file `make flag` edits, mounted read-only. flagd hot-reloads it, and so do we.
FLAGD_FILE = os.environ.get("FLAGD_FILE", "/etc/flagd/demo.flagd.json")

# How often the watcher re-stats the flag file. `make flag` rewrites the file IN PLACE, so an
# inode watch would miss the edit entirely; a poll on (mtime, size) with a content hash behind it
# catches an in-place write, costs one stat() per tick, and needs no inotify inside the container.
# Two seconds is well under the time it takes a fault to show up in metrics (60s scrapes), so the
# recorded timestamp is never the limiting factor in "what changed just before 14:02".
FLAGD_POLL_SECONDS = float(os.environ.get("FLAGD_POLL_SECONDS", "2"))

# A short timeout means a stalled Postgres becomes a clear tool error fast, not a hung graph node.
DB_TIMEOUT_SECONDS = float(os.environ.get("DB_TIMEOUT_SECONDS", "10"))

# /health must never block on Postgres: compose's healthcheck gives the whole request 3 seconds,
# and on a loaded machine a connect to the neighbouring container has been measured at 5s, which
# would mark the container unhealthy over a database that is merely slow. So the watcher pings
# Postgres on its own schedule and /health reports what the watcher last saw, with the time it
# saw it. Two connections a minute is nothing; a flapping healthcheck is not.
DB_PING_INTERVAL_SECONDS = float(os.environ.get("DB_PING_INTERVAL_SECONDS", "30"))

# Only used by the fallback probe, when the server runs with no watcher at all.
HEALTH_PROBE_TIMEOUT_SECONDS = float(os.environ.get("HEALTH_PROBE_TIMEOUT_SECONDS", "2"))
HEALTH_PROBE_CACHE_SECONDS = float(os.environ.get("HEALTH_PROBE_CACHE_SECONDS", "15"))

HOST = os.environ.get("MCP_HOST", "0.0.0.0")  # noqa: S104 - container-internal only
PORT = int(os.environ.get("MCP_PORT", "9004"))

# This server's own table. Session 6 owns Firebreak's schema and its Alembic setup; see the
# decision log. The watcher creates it idempotently at startup.
CHANGE_LOG_TABLE = "change_log"

# The source and kind the watcher writes. Both columns exist so that a deploy, a container restart
# or a remediation action can land in the same table later without a schema change.
FLAGD_SOURCE = "flagd"
KIND_FLAG_CHANGE = "flag_change"
KIND_FLAG_BASELINE = "flag_baseline"
