"""The eval runner: inject a fault, let Firebreak investigate it, score what it said, revert.

    uv run --with pydantic --with pyyaml evals/runner/run.py --scenario payment-flag-100
    uv run --with pydantic --with pyyaml evals/runner/run.py --difficulty easy --variant both

It runs on the host, not in a container, because the fault it injects is a write to the flagd
file the lab watches, and because comparing the two architectures means recreating the
firebreak service with a different `GRAPH_VARIANT`. Everything else it does, it does through
the same HTTP surfaces a person uses.

**It never shortcuts the system under test.** The fault is real, the alert comes from
Prometheus, the run is started by intake, and the approval is a real approval posted to
Sevline by a real responder account. The only things the runner knows that a person would not
are the scenario's ground truth and where the flag file lives.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import lab
import report as reporting
import scenario as scenarios
from score import aggregate, score

FIREBREAK = "http://localhost:8000"
SEVLINE = "http://localhost"
DONE = {"resolved", "escalated", "failed", "rejected"}


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


# --- talking to the two services ---------------------------------------------------------


def get(url: str, cookie: str = "") -> Any:
    request = urllib.request.Request(url, headers={"Cookie": cookie} if cookie else {})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def post(url: str, body: dict[str, Any], cookie: str = "") -> tuple[int, Any, str]:
    headers = {"Content-Type": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    request = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return (
                response.status,
                json.loads(response.read()),
                response.headers.get("Set-Cookie", ""),
            )
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}"), ""


def login(email: str, password: str) -> str:
    """A real session cookie for a real responder: the eval approves things as a person does."""
    status, _, cookie = post(
        f"{SEVLINE}/api/auth/login", {"email": email, "password": password}
    )
    if status != 200 or not cookie:
        raise lab.LabUnavailable(f"could not sign in as {email} ({status})")
    return cookie.split(";")[0]


def healthy() -> dict[str, Any]:
    body = get(f"{FIREBREAK}/health")
    if body.get("status") != "ok":
        raise lab.LabUnavailable(
            f"firebreak is {body.get('status')}: {body.get('degraded')}"
        )
    return body


# --- one scenario ------------------------------------------------------------------------


def newest_run_after(started: dt.datetime) -> dict[str, Any] | None:
    for run in get(f"{FIREBREAK}/agent/runs?limit=10").get("runs", []):
        when = run.get("startedAt")
        if when and dt.datetime.fromisoformat(when) >= started:
            return run
    return None


def approve_proposal(incident_id: str, cookie: str) -> dict[str, Any]:
    """Approve whatever action is awaiting a decision on this incident.

    The spec calls for the runner to auto-approve and record what *would* have been asked, and
    this is that -- but it goes through `POST /decision` with a responder's own session, so the
    remediation service's check (that Sevline itself records this exact action as approved)
    still has to pass. An eval that bypassed the approval would be measuring a system nobody
    is going to run.
    """
    incident = get(f"{SEVLINE}/api/incidents/{incident_id}", cookie)["incident"]
    status, body, _ = post(
        f"{SEVLINE}/api/incidents/{incident_id}/decision",
        {
            "decision": "approve",
            "reason": "Approved by the eval runner.",
            "version": incident["version"],
        },
        cookie,
    )
    return {
        "status": status,
        "ok": status == 200,
        "error": None if status == 200 else body,
    }


def run_one(
    scene: scenarios.Scenario,
    variant: str,
    cookie: str,
    *,
    approve: bool,
    cooldown: int,
) -> dict[str, Any]:
    note: list[str] = []
    before = lab.variant_of(scene.inject.key) if scene.flag else None
    injected_at = now()

    if scene.flag:
        lab.set_flag(scene.inject.key, scene.inject.value)
        note.append(f"{scene.inject.key}: {before} -> {scene.inject.value}")
    if not scene.inject.record_change and scene.flag:
        # The watcher polls, so give it time to write the row before deleting it. Deleting
        # first would race and leave the evidence in place, quietly turning a hard scenario
        # into an easy one -- the failure mode worth guarding against, since it would show up
        # as the agent doing suspiciously well.
        time.sleep(15)
        gone = lab.forget_change(scene.inject.key, injected_at.isoformat())
        note.append(f"change rows deleted: {gone}")
        if gone == 0:
            note.append(
                "WARNING: no change row to delete; this ran as an easy scenario"
            )

    try:
        listing = lab.wait_for(
            lambda: newest_run_after(injected_at), scene.timeouts.alert, 10, "alert"
        )
        if listing is None:
            return {
                "scenario": scene.id,
                "variant": variant,
                "status": "no_run",
                "note": "; ".join([*note, f"no alert within {scene.timeouts.alert}s"]),
            }

        run_id, incident = (
            listing["runId"],
            listing.get("incidentId") or listing.get("incident"),
        )
        lab.psql(f"UPDATE runs SET scenario_id = '{scene.id}' WHERE id = '{run_id}'")
        note.append(f"run {run_id} on {listing.get('incident')}")

        approved = None
        deadline = time.monotonic() + scene.timeouts.diagnosis
        snapshot: dict[str, Any] = {}
        while time.monotonic() < deadline:
            snapshot = get(f"{FIREBREAK}/agent/incidents/{incident}/run")
            if (
                approve
                and approved is None
                and snapshot.get("proposal")
                and not snapshot.get("decision")
            ):
                approved = approve_proposal(incident, cookie)
                note.append(
                    f"approved: {approved['ok']}"
                    + ("" if approved["ok"] else f" {approved['error']}")
                )
            if snapshot.get("status") in DONE:
                break
            time.sleep(10)

        row = score(snapshot, scene)
        row["note"] = "; ".join(note)
        row["approved"] = bool(approved and approved["ok"])
        return row
    finally:
        if scene.flag and before is not None:
            lab.set_flag(scene.inject.key, before)
        time.sleep(cooldown)


def set_variant(variant: str) -> None:
    """Recreate firebreak with the architecture this phase measures.

    `GRAPH_VARIANT` is read at intake, so it is a property of the process rather than of the
    request. Switching it means recreating the container -- about forty seconds -- which is
    why the runner does all of one architecture's scenarios before the other's rather than
    interleaving them.
    """
    subprocess.run(
        [*lab.COMPOSE, "up", "--detach", "--wait", "firebreak"],
        env={**__import__("os").environ, "GRAPH_VARIANT": variant},
        check=True,
        capture_output=True,
        timeout=300,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", action="append", help="scenario id; repeatable")
    parser.add_argument("--difficulty", choices=["easy", "hard"])
    parser.add_argument(
        "--variant", choices=["multi", "single", "both"], default="multi"
    )
    parser.add_argument(
        "--no-approve", action="store_true", help="never approve a proposal"
    )
    parser.add_argument(
        "--cooldown", type=int, default=60, help="seconds between scenarios"
    )
    parser.add_argument("--email", default="priya@sevline.dev")
    parser.add_argument("--password", default="sevline-demo")
    parser.add_argument("--list", action="store_true", help="print the suite and stop")
    args = parser.parse_args()

    chosen = scenarios.select(args.scenario, args.difficulty)
    if args.list:
        for s in chosen:
            print(
                f"{s.id:34} {s.difficulty:5} {s.expected.root_cause_service:16} "
                f"{s.expected.cause_category:13} {s.inject.key}={s.inject.value}"
            )
        return 0
    if not chosen:
        print("no scenarios selected", file=sys.stderr)
        return 1

    healthy()
    cookie = login(args.email, args.password)
    variants = ["multi", "single"] if args.variant == "both" else [args.variant]

    rows: list[dict[str, Any]] = []
    started = now()
    for variant in variants:
        if len(variants) > 1 or variant != "multi":
            set_variant(variant)
            healthy()
        for scene in chosen:
            print(f"→ {scene.id} [{variant}]", flush=True)
            try:
                row = run_one(
                    scene,
                    variant,
                    cookie,
                    approve=not args.no_approve,
                    cooldown=args.cooldown,
                )
            except lab.LabUnavailable as exc:
                row = {
                    "scenario": scene.id,
                    "variant": variant,
                    "status": "error",
                    "note": str(exc),
                }
            row.setdefault("variant", variant)
            rows.append(row)
            print(
                f"   {json.dumps({k: row.get(k) for k in ('status', 'top1', 'proposedAction', 'usd')})}",
                flush=True,
            )
    if len(variants) > 1:
        set_variant("multi")

    summary = {
        v: aggregate([r for r in rows if r.get("variant") == v]) for v in variants
    }
    paths = reporting.write(rows, summary, started)
    print(f"\n{paths['markdown']}")
    print(reporting.markdown(rows, summary, started))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
