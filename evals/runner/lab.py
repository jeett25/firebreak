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
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
FLAGS = ROOT / "infra" / "otel-demo" / "run" / "flagd" / "demo.flagd.json"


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
