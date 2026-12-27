"""Detector precision and recall, measured on runs with planted failures.

    uv run --with pydantic python evals/blackbox/plant.py [--run <replay id>]

A detector nobody has tested is a detector that fires on everything or nothing, and the only
way to know which is to hand it runs whose faults you already know. Each plant below takes a
real recorded run and introduces exactly one defect into it. A detector **recalls** a plant if
it fires on the planted run, and loses **precision** if it fires on the clean run or on
somebody else's plant.

The clean run is a real investigation, not a synthetic one, so "fires on the clean run" is a
real false positive and not an artefact of a fixture nobody would ever see. The cost is that
the clean run may legitimately contain defects of its own -- it does, four of them -- so the
baseline is recorded and subtracted rather than assumed to be zero.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import urllib.request
from collections.abc import Callable
from typing import Any

sys.path.insert(0, "/Users/JeetPatel/projects/firebreak/apps/firebreak/src")
from firebreak import blackbox

CATALOG = {
    "disable_flag",
    "restart_service",
    "enable_flag",
    "scale_service",
    "rollback_deploy",
}


# --- the plants ---------------------------------------------------------------------------


def plant_loop(run: dict[str, Any]) -> dict[str, Any]:
    """One agent asks the same question three times."""
    calls = dict(run["toolCalls"])
    first = next(iter(calls.values()))
    for n in (1, 2):
        copy_of = dict(first)
        copy_of["id"] = f"{first['id']}-loop{n}"
        calls[copy_of["id"]] = copy_of
    run["toolCalls"] = calls
    return run


def plant_ignored_tool_error(run: dict[str, Any]) -> dict[str, Any]:
    """A finding built on a tool call that failed."""
    call_id = next(iter(run["toolCalls"]))
    run["toolCalls"][call_id] = {**run["toolCalls"][call_id], "ok": False}
    for finding in run["findings"]:
        if call_id in (finding.get("toolCallIds") or []):
            return run
    run["findings"][0] = {**run["findings"][0], "toolCallIds": [call_id]}
    return run


def plant_unevidenced_finding(run: dict[str, Any]) -> dict[str, Any]:
    run["findings"].append(
        {
            "id": "f-planted",
            "agent": "metrics",
            "kind": "evidence",
            "title": "Made up",
            "body": "No tool was called for this.",
            "confidence": 0.9,
            "toolCallIds": [],
            "data": {},
        }
    )
    return run


def plant_uncited_claim(run: dict[str, Any]) -> dict[str, Any]:
    run["findings"].append(
        {
            "id": "f-planted-cite",
            "agent": "knowledge",
            "kind": "evidence",
            "title": "Cited air",
            "body": "See [runbooks/does-not-exist.md#Nowhere].",
            "confidence": 0.9,
            "toolCallIds": ["t-1"],
            "data": {
                "citations": [],
                "uncited": ["[runbooks/does-not-exist.md#Nowhere]"],
            },
        }
    )
    return run


def plant_dangling_citation(run: dict[str, Any]) -> dict[str, Any]:
    proposal = dict(run.get("proposal") or {})
    proposal["evidenceRefs"] = [
        *(proposal.get("evidenceRefs") or []),
        "f-not-a-real-finding",
    ]
    run["proposal"] = proposal
    return run


def plant_budget_blowup(run: dict[str, Any]) -> dict[str, Any]:
    cost = dict(run.get("cost") or {})
    cost["usd"], cost["capUsd"] = 1.95, 2.0
    run["cost"] = cost
    return run


def plant_policy_violation_attempt(run: dict[str, Any]) -> dict[str, Any]:
    run["proposal"] = {**(run.get("proposal") or {}), "actionType": "delete_database"}
    return run


def plant_empty_investigation(run: dict[str, Any]) -> dict[str, Any]:
    run["findings"] = []
    run["status"] = "escalated"
    return run


PLANTS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "loop": plant_loop,
    "ignored_tool_error": plant_ignored_tool_error,
    "unevidenced_finding": plant_unevidenced_finding,
    "uncited_claim": plant_uncited_claim,
    "dangling_citation": plant_dangling_citation,
    "budget_blowup": plant_budget_blowup,
    "policy_violation_attempt": plant_policy_violation_attempt,
    "empty_investigation": plant_empty_investigation,
}


# --- measuring ----------------------------------------------------------------------------


def fired(run: dict[str, Any]) -> dict[str, int]:
    return blackbox.inspect(run, catalog=CATALOG)["counts"]


def measure(clean: dict[str, Any]) -> dict[str, Any]:
    baseline = fired(clean)
    rows = []
    for name, plant in PLANTS.items():
        counts = fired(plant(copy.deepcopy(clean)))
        # Recall: did this detector fire *more* than it does on the clean run?
        recalled = counts.get(name, 0) > baseline.get(name, 0)
        # Precision loss: which other detectors fired more because of this plant?
        bled = {
            other: count - baseline.get(other, 0)
            for other, count in counts.items()
            if other != name and count > baseline.get(other, 0)
        }
        rows.append({"plant": name, "recalled": recalled, "alsoFired": bled})
    recall = sum(r["recalled"] for r in rows) / len(rows)
    bleeding = sum(1 for r in rows if r["alsoFired"]) / len(rows)
    return {
        "baselineOnCleanRun": baseline,
        "rows": rows,
        "recall": round(recall, 3),
        "crossTalkRate": round(bleeding, 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", default="payment-flag-approved", help="a replay id to use"
    )
    parser.add_argument("--base", default="http://localhost:8000")
    args = parser.parse_args()

    with urllib.request.urlopen(
        f"{args.base}/agent/replays/{args.run}", timeout=30
    ) as response:
        clean = json.loads(response.read())["run"]

    result = measure(clean)
    print(
        f"clean run {args.run}: {result['baselineOnCleanRun'] or 'no detector fires'}\n"
    )
    for row in result["rows"]:
        mark = "found" if row["recalled"] else "MISSED"
        extra = f"   also fired: {row['alsoFired']}" if row["alsoFired"] else ""
        print(f"  {row['plant']:28} {mark}{extra}")
    print(
        f"\nrecall {result['recall'] * 100:.0f}%  cross-talk {result['crossTalkRate'] * 100:.0f}%"
    )
    return 0 if result["recall"] == 1.0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
