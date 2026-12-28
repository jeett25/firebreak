"""The lab, as the runner touches it: flags, the change log, and waiting for things.

Kept apart from the runner so that what the eval *does to the world* is one short file a
person can audit. Everything here is confined to the demo lab: the flag file flagd watches,
and the change-log row the flag watcher wrote about it.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import time
import urllib.error
import urllib.request
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
FLAGS = ROOT / "infra" / "otel-demo" / "run" / "flagd" / "demo.flagd.json"
PROMETHEUS = "http://localhost:9090"

# The run statuses Firebreak treats as open, mirrored from `db/models.py`. A run in any of
# these holds its alert group, which is exactly the behaviour the reset has to undo.
OPEN_RUN_STATUSES = (
    "intake",
    "investigating",
    "awaiting_approval",
    "executing",
    "verifying",
)


def _compose() -> list[str]:
    """The compose command for the stack that is actually running.

    Not a hardcoded `-f docker-compose.yml`: the dev overlay adds the source and `evals`
    mounts, and recreating a service without it would quietly strip them -- so an eval run
    that switched architectures would also turn off cassette recording, and the next
    recording would be empty for a reason nobody could see. Compose writes the files it was
    started with onto every container it creates, so the running stack is asked rather than
    assumed.
    """
    default = ["docker", "compose", "-f", str(ROOT / "infra" / "docker-compose.yml")]
    try:
        seen = subprocess.run(
            [
                "docker",
                "inspect",
                "firebreak-firebreak-1",
                "--format",
                '{{index .Config.Labels "com.docker.compose.project.config_files"}}',
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return default
    files = [f for f in seen.split(",") if f]
    if not files:
        return default
    command = ["docker", "compose"]
    for f in files:
        command += ["-f", f]
    return command


COMPOSE = _compose()


class LabUnavailable(RuntimeError):
    pass


def flags() -> dict[str, Any]:
    if not FLAGS.exists():
        raise LabUnavailable(f"{FLAGS} does not exist; run `make lab` first")
    return json.loads(FLAGS.read_text())["flags"]


def variant_of(key: str) -> str:
    return flags()[key]["defaultVariant"]


def set_flag(key: str, variant: str) -> str:
    """Set one flag, in place. flagd notices the write and reloads within a second or two."""
    document = json.loads(FLAGS.read_text())
    flag = document["flags"].get(key)
    if flag is None:
        raise LabUnavailable(f"unknown flag {key!r}")
    if variant not in flag["variants"]:
        raise LabUnavailable(
            f"{key} has variants {', '.join(flag['variants'])}, not {variant!r}"
        )
    before = flag["defaultVariant"]
    flag["defaultVariant"] = variant
    # Written in place rather than replaced, because flagd holds a watch on the inode.
    FLAGS.write_text(json.dumps(document, indent=2) + "\n")
    return before


def psql(sql: str) -> str:
    """One statement against Postgres, through the container. Used for two things only:
    deleting the change row of a `hard` scenario, and reading a run's outcome."""
    result = subprocess.run(
        [
            *COMPOSE,
            "exec",
            "-T",
            "postgres",
            "psql",
            "-U",
            "firebreak",
            "-d",
            "firebreak",
            "-At",
            "-c",
            sql,
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,  # the message matters more than the exception; it is raised below
    )
    if result.returncode != 0:
        raise LabUnavailable(f"psql failed: {result.stderr.strip()[:200]}")
    return result.stdout.strip()


def forget_change(key: str, since: str) -> int:
    """Delete the change rows the watcher wrote for this flag since a given instant.

    This is what makes a `hard` scenario hard, and it is a deletion from a log, so it is worth
    being exact about what it does and does not do: it removes the *record* that the flag
    moved. The flag really did move, the fault is real, and every other signal -- metrics,
    traces, logs -- is untouched. What the agent loses is the shortcut.
    """
    deleted = psql(
        f"WITH gone AS (DELETE FROM change_log WHERE target = '{key}' "
        f"AND occurred_at >= '{since}' RETURNING 1) SELECT count(*) FROM gone"
    )
    return int(deleted or 0)


def wait_for(
    predicate: Any, timeout: float, interval: float = 5.0, label: str = ""
) -> Any:
    """Poll until `predicate` returns something truthy, or give up. Returns None on timeout."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        answer = predicate()
        if answer:
            return answer
        time.sleep(interval)
    return None


# --- resetting between attempts ----------------------------------------------------------
#
# The spec's loop starts with "reset the environment", and for a long time this runner did
# not. The cost was invisible and expensive: a second attempt at the same scenario reported
# "no alert within 300s" for a fault that had fired perfectly, because Firebreak had attached
# the new alert to the run the *previous* attempt left open. `claim_run_for_group` is right to
# do that -- a repeat alert during an open investigation is the same outage -- so the fix
# belongs here, in the harness, and not in the rule.


def open_runs() -> list[str]:
    """Run ids Firebreak still considers open."""
    statuses = ", ".join(f"'{s}'" for s in OPEN_RUN_STATUSES)
    rows = psql(f"SELECT id FROM runs WHERE status IN ({statuses})")
    return [row for row in rows.splitlines() if row]


def settle_open_runs() -> list[str]:
    """Close every open run so the next alert starts a new one.

    Marked `failed` rather than `resolved`: these runs did not conclude anything, and a report
    that counted them as resolutions would be a lie told by the harness. The runner owns the
    lab outright, so settling every open run is safe here and nowhere else.
    """
    ids = open_runs()
    if ids:
        statuses = ", ".join(f"'{s}'" for s in OPEN_RUN_STATUSES)
        psql(
            "UPDATE runs SET status = 'failed', "
            "error = COALESCE(error, 'Closed by the eval runner before a new attempt.') "
            f"WHERE status IN ({statuses})"
        )
    return ids


def firing(services: set[str] | None = None) -> list[str]:
    """Alerts Prometheus currently has firing, optionally only for some services."""
    try:
        with urllib.request.urlopen(
            f"{PROMETHEUS}/api/v1/alerts", timeout=15
        ) as response:
            alerts = json.loads(response.read())["data"]["alerts"]
    except (urllib.error.URLError, OSError, KeyError, ValueError) as exc:
        raise LabUnavailable(f"could not read Prometheus alerts: {exc}") from exc
    out = []
    for alert in alerts:
        labels = alert.get("labels", {})
        if alert.get("state") != "firing":
            continue
        if services and labels.get("service_name") not in services:
            continue
        out.append(f"{labels.get('alertname')}/{labels.get('service_name')}")
    return out


def wait_until_quiet(services: set[str], timeout: float) -> list[str]:
    """Wait for the lab's alerts to clear. Returns whatever is still firing.

    Needed because the error-ratio rule is a two-minute rate: reverting a flag does not clear
    the alert for another two or three minutes, and an alert that never resolved is never
    re-notified either (`repeat_interval` is an hour). Injecting into that silence looks
    exactly like a fault that failed to fire.
    """
    deadline = time.monotonic() + timeout
    still = firing(services)
    while still and time.monotonic() < deadline:
        time.sleep(10)
        still = firing(services)
    return still
