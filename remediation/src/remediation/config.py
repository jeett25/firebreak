"""Every environment variable this service reads, in one place.

Read once at import, so a missing setting is a startup problem rather than a surprise
mid-incident. Nothing here touches the network: `app.py` decides what to do when a dependency
is absent, and `/health` reports which of them are missing -- this service has to be able to
say "I cannot verify, because Prometheus is unreachable" rather than silently calling an
unverified action verified.
"""

from __future__ import annotations

import os


def _str(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    return float(raw) if raw else default


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


# --- identity --------------------------------------------------------------------------

SERVICE_NAME = _str("OTEL_SERVICE_NAME", "remediation")
VERSION = _str("REMEDIATION_VERSION", "0.1.0")
# What the agent card advertises as its own address. A card that names an unreachable URL is
# worse than no card, so this is explicit rather than guessed from the request's Host header.
PUBLIC_URL = _str("REMEDIATION_PUBLIC_URL", "http://remediation:8100")
HOST = _str("REMEDIATION_HOST", "0.0.0.0")  # noqa: S104 - container-internal only
PORT = _int("REMEDIATION_PORT", 8100)

# --- the policy ------------------------------------------------------------------------

POLICY_PATH = _str("POLICY_PATH", "/app/policy.yaml")

# --- the write paths ---------------------------------------------------------------------

# Mounted read-WRITE here, and read-only everywhere else in the system. This is the whole of
# the flag write path.
FLAGD_FILE = _str("FLAGD_FILE", "/etc/flagd/demo.flagd.json")
# The Docker Engine API, for restart_service. Absent means restarts are unavailable and say
# so, rather than failing at the moment one is approved.
DOCKER_SOCKET = _str("DOCKER_SOCKET", "/var/run/docker.sock")

# --- what it talks to --------------------------------------------------------------------

SEVLINE_URL = _str("SEVLINE_URL", "http://sevline-api:4000")
# Its OWN token, not Firebreak's. Two tokens because two processes: revoking the agents'
# access must not also revoke the ability to check whether a human approved something.
SEVLINE_SERVICE_TOKEN = _str("SEVLINE_SERVICE_TOKEN")
SEVLINE_TIMEOUT_SECONDS = _float("SEVLINE_TIMEOUT_SECONDS", 15.0)

PROMETHEUS_URL = _str("PROMETHEUS_URL", "http://prometheus:9090")
PROMETHEUS_TIMEOUT_SECONDS = _float("PROMETHEUS_TIMEOUT_SECONDS", 15.0)

DATABASE_URL = _str("DATABASE_URL")
DB_TIMEOUT_SECONDS = _float("DB_TIMEOUT_SECONDS", 10.0)
# The table mcp-changes owns and the Change specialist reads. Remediation writes its own row
# into it so a flag it changed is attributed, rather than being discovered by the file watcher
# two seconds later as an anonymous edit.
CHANGE_LOG_TABLE = "change_log"
CHANGE_SOURCE = "remediation"

# --- the narrator ------------------------------------------------------------------------

# An OpenAI-compatible endpoint. Groq's is the one the rest of the system uses, and the
# Agents SDK speaks to it through its chat-completions model rather than the Responses API.
LLM_BASE_URL = _str("LLM_BASE_URL", "https://api.groq.com/openai/v1")
LLM_API_KEY = _str("GROQ_API_KEY")
NARRATOR_MODEL = _str("NARRATOR_MODEL", "openai/gpt-oss-20b")
NARRATOR_TIMEOUT_SECONDS = _float("NARRATOR_TIMEOUT_SECONDS", 30.0)
# One turn. The narrator has no tools and nothing to decide; more turns would only be more
# chances for it to invent a step that never ran.
NARRATOR_MAX_TURNS = _int("NARRATOR_MAX_TURNS", 2)
