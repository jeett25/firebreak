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
from lab import wait_for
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
    status, _, cookie = post(f"{SEVLINE}/api/auth/login", {"email": email, "password": password})
    if status != 200 or not cookie:
        raise lab.LabUnavailable(f"could not sign in as {email} ({status})")
    return cookie.split(";")[0]


def healthy() -> dict[str, Any]:
    body = get(f"{FIREBREAK}/health")
    if body.get("status") != "ok":
        raise lab.LabUnavailable(f"firebreak is {body.get('status')}: {body.get('degraded')}")
    return body


# --- one scenario ------------------------------------------------------------------------


def newest_run_after(started: dt.datetime) -> dict[str, Any] | None:
    for run in get(f"{FIREBREAK}/agent/runs?limit=10").get("runs", []):
        when = run.get("startedAt")
        if when and dt.datetime.fromisoformat(when) >= started:
            return run
    return None


def sevline_id_for(incident_key: str) -> str | None:
    """Sevline's own id for an incident, given the key a person reads.

    Sevline addresses an incident by its Mongo `_id` and *only* by that: `loadIncident`
    rejects anything that is not a valid ObjectId before it looks anything up. Firebreak
    already stores the id it was given when it opened the incident, so it is read from there
    rather than guessed at or searched for.
    """
    found = lab.psql(
        f"SELECT sevline_incident_id FROM runs WHERE sevline_key = '{incident_key}' "
        "ORDER BY started_at DESC LIMIT 1"
    )
    return found or None


def action_request_for(run_id: str) -> str | None:
    """The ActionRequest this run created, if it has created one."""
    found = lab.psql(f"SELECT action_request_id FROM runs WHERE id = '{run_id}'")
    return found or None


def incident_of(run_id: str) -> str | None:
    """The incident key this run is attached to, once it has one."""
    for run in get(f"{FIREBREAK}/agent/runs?limit=20").get("runs", []):
        if run.get("runId") == run_id:
            return run.get("incidentId") or run.get("incident") or None
    return None


def approve_proposal(incident_key: str, run_id: str, cookie: str) -> dict[str, Any]:
    """Approve whatever action is awaiting a decision on this incident.

    The spec calls for the runner to auto-approve and record what *would* have been asked, and
    this is that -- but it goes through the same two calls a responder's browser makes, with a
    responder's own session, so the remediation service's check (that Sevline itself records
    this exact action as approved) still has to pass. An eval that bypassed the approval would
    be measuring a system nobody is going to run.

    Two things here were wrong until a real run exercised them, and both failed as a 404 that
    said nothing useful: the decision endpoint is on the *action*, not the incident, and the
    incident is addressed by its Mongo id, not by `INC-17`.
    """
    incident_id = sevline_id_for(incident_key)
    if not incident_id:
        return {"status": 0, "ok": False, "error": f"no sevline id for {incident_key}"}

    listing = get(f"{SEVLINE}/api/incidents/{incident_id}/actions", cookie)
    items = listing.get("items", [])
    mine = action_request_for(run_id)
    # One incident can carry several proposals -- an earlier attempt's, a replan's -- so the
    # run's own ActionRequest id is used when there is one. Approving a *different* run's
    # proposal would still return 200 and would quietly score this run as recovered.
    awaiting = [
        action
        for action in items
        if action.get("status") in ("proposed", "awaiting_approval", "pending")
        and (mine is None or action.get("id") == mine)
    ]
    if not awaiting:
        return {
            "status": 0,
            "ok": False,
            "error": f"no action awaiting a decision for {run_id} "
            f"(mine={mine}, seen={[(a.get('id'), a.get('status')) for a in items]})",
        }

    action = awaiting[0]
    status, body, _ = post(
        f"{SEVLINE}/api/actions/{action['id']}/decision",
        {
            "decision": "approve",
            "reason": "Approved by the eval runner.",
            "version": action["version"],
        },
        cookie,
    )
    return {
        "status": status,
        "ok": status == 200,
        "actionId": action["id"],
        "actionType": action.get("actionType"),
        "error": None if status == 200 else body,
    }


def run_one(
    scene: scenarios.Scenario,
    variant: str,
    cookie: str,
    *,
    approve: bool,
    cooldown: int,
    quiet: int,
) -> dict[str, Any]:
    note: list[str] = []
    before = lab.variant_of(scene.inject.key) if scene.flag else None

    # Reset first. Both of these were learned the hard way, and both show up as a scenario
    # that "did not fire" rather than as an error.
    settled = lab.settle_open_runs()
    if settled:
        note.append(f"settled open runs: {', '.join(settled)}")
    watched = {scene.expected.root_cause_service, *scene.expected.also_affected}
    still = lab.wait_until_quiet(watched, quiet)
    if still:
        note.append(f"WARNING: still firing at injection: {', '.join(still)}")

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
            note.append("WARNING: no change row to delete; this ran as an easy scenario")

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

        run_id = listing["runId"]
        # A run is listed from the moment intake claims it, which is *before* it has opened
        # the Sevline incident -- so the key can still be null here. The run snapshot is only
        # addressable by incident, and polling `/agent/incidents/None/run` is a 404 that
        # stops the suite with a stack trace instead of a scored row.
        incident = wait_for(
            lambda: incident_of(run_id) or None,
            60,
            5,
            "incident key",
        )
        if not incident:
            return {
                "scenario": scene.id,
                "variant": variant,
                "status": "no_run",
                "note": "; ".join([*note, f"run {run_id} never opened a Sevline incident"]),
            }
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
                approved = approve_proposal(incident, run_id, cookie)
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
            reverted_at = now()
            lab.set_flag(scene.inject.key, before)
            # Forget the *revert*, always, in every scenario. The cleanup is the harness
            # tidying up after itself, not an event in the world the next scenario inhabits,
            # and leaving it in the change feed poisons that scenario: measured on 2026-12-29,
            # both arms of product-catalog-lock-contention blamed the previous scenario's
            # revert of `productCatalogFailure` and proposed `enable_flag` to put it back. The
            # injection row is a different matter and is kept unless the scenario says
            # otherwise -- that row is the evidence a `hard` scenario is defined by removing.
            time.sleep(15)
            forgotten = lab.forget_change(scene.inject.key, reverted_at.isoformat())
            if forgotten:
                note.append(f"revert rows deleted: {forgotten}")
        time.sleep(cooldown)


def set_variant(
    variant: str, allowlist: set[str] | None = None, *, fallbacks: bool = False
) -> None:
    """Recreate firebreak with the architecture this phase measures.

    `GRAPH_VARIANT` is read at intake, so it is a property of the process rather than of the
    request. Switching it means recreating the container -- about forty seconds -- which is
    why the runner does all of one architecture's scenarios before the other's rather than
    interleaving them.

    `allowlist` is passed through as `INTAKE_SERVICE_ALLOWLIST`, and is the reason a measured
    suite can be afforded at all: the lab raises background alerts on services no scenario
    touches, and each one would otherwise open a full investigation out of the same daily
    allowance the suite needs. It gates opening a run, never joining one.
    """
    env = {**__import__("os").environ, "GRAPH_VARIANT": variant}
    if allowlist:
        env["INTAKE_SERVICE_ALLOWLIST"] = ",".join(sorted(allowlist))
    if not fallbacks:
        # Comparability over completion. Failover is a production virtue and a measurement
        # hazard: a run that quietly finished on a different model is not comparable with one
        # that did not, and the two arms would differ by model rather than by architecture. With
        # the chain empty, running out of budget fails the run loudly instead.
        env["LLM_FALLBACK_MODELS"] = ""
    subprocess.run(
        [*lab.COMPOSE, "up", "--detach", "--wait", "firebreak"],
        env=env,
        check=True,
        capture_output=True,
        timeout=300,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", action="append", help="scenario id; repeatable")
    parser.add_argument("--difficulty", choices=["easy", "hard"])
    parser.add_argument("--variant", choices=["multi", "single", "both"], default="multi")
    parser.add_argument("--no-approve", action="store_true", help="never approve a proposal")
    parser.add_argument("--cooldown", type=int, default=60, help="seconds between scenarios")
    parser.add_argument(
        "--quiet",
        type=int,
        default=300,
        help="seconds to wait for the lab's alerts to clear before injecting",
    )
    parser.add_argument("--email", default="priya@sevline.dev")
    parser.add_argument("--password", default="sevline-demo")
    parser.add_argument("--list", action="store_true", help="print the suite and stop")
    parser.add_argument(
        "--fallbacks",
        action="store_true",
        help="leave LLM_FALLBACK_MODELS in place; a run may finish on another model",
    )
    parser.add_argument(
        "--no-allowlist",
        action="store_true",
        help="investigate every alert, including the lab's background noise (costs budget)",
    )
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
        for scene in chosen:
            print(f"→ {scene.id} [{variant}]", flush=True)
            # Recreated per scenario, not per variant, so the allow-list is this scenario's own
            # blast radius rather than the union of the suite's: a `recommendation` alert is
            # legitimate while product-catalog is broken and is pure noise while payment is.
            # The recreate costs about forty seconds and is worth it twice over, because it
            # also clears any model wrongly left marked spent by an earlier 429's retry_delay.
            allowed = (
                None
                if args.no_allowlist
                else {
                    service
                    for service in (
                        scene.expected.root_cause_service,
                        *scene.expected.also_affected,
                    )
                    if service
                }
            )
            set_variant(variant, allowed, fallbacks=args.fallbacks)
            health = healthy()
            if allowed:
                print(f"   may open a run: {', '.join(sorted(allowed))}", flush=True)
            try:
                row = run_one(
                    scene,
                    variant,
                    cookie,
                    approve=not args.no_approve,
                    cooldown=args.cooldown,
                    quiet=args.quiet,
                )
            except lab.LabUnavailable as exc:
                row = {
                    "scenario": scene.id,
                    "variant": variant,
                    "status": "error",
                    "note": str(exc),
                }
            row.setdefault("variant", variant)
            row.setdefault("models", (health.get("models") or {}).get("commander"))
            spent = (healthy().get("models") or {}).get("spent") or {}
            if spent:
                # A model marked spent *during* a scenario means that scenario may have been
                # scored on a degraded or abandoned run. It belongs next to the row, not in a log.
                row["note"] = "; ".join(
                    filter(None, [row.get("note"), f"spent during this run: {sorted(spent)}"])
                )
            rows.append(row)
            shown = ("status", "top1", "proposedAction", "usd")
            print(f"   {json.dumps({k: row.get(k) for k in shown})}", flush=True)
            # Without this a failed scenario printed four nulls and no reason, and the only way
            # to learn why was to run it again.
            if row.get("note"):
                print(f"   note: {row['note']}", flush=True)
    # Leave the deployment as it was found: multi, every service able to open a run, and the
    # failover chain back in place.
    set_variant("multi", None, fallbacks=True)

    summary = {v: aggregate([r for r in rows if r.get("variant") == v]) for v in variants}
    paths = reporting.write(rows, summary, started)
    print(f"\n{paths['markdown']}")
    print(reporting.markdown(rows, summary, started))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
