"""List the ActionRequests on one incident, from the host.

`make actions I=INC-14`. There is no public read-only view of an incident's actions outside the
UI, and during Session 8 the question "what state is that action actually in" came up often
enough to be worth a command: the approval card shows one view, the agent panel another, and
when they disagree the record is what settles it.

Goes through Caddy with Firebreak's own service token, which is the same path the agent uses --
so a token that cannot read actions fails here in the same way, with Sevline's own message.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ENV = Path(__file__).parent / ".env"
BASE = "http://localhost"


def token() -> str:
    if not ENV.exists():
        raise SystemExit(f"{ENV} does not exist; run `make up` first")
    for line in ENV.read_text().splitlines():
        if line.startswith("SEVLINE_SERVICE_TOKEN="):
            value = line.partition("=")[2].strip()
            if value:
                return value
    raise SystemExit(
        "SEVLINE_SERVICE_TOKEN is empty in infra/.env; issue one with `make token` and put it there"
    )


def get(path: str, bearer: str) -> dict:
    request = urllib.request.Request(  # noqa: S310 - fixed localhost scheme
        f"{BASE}{path}", headers={"Authorization": f"Bearer {bearer}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        raise SystemExit(f"{path} -> {exc.code}: {body[:400]}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"cannot reach Sevline at {BASE}: {exc.reason}") from exc


def resolve(key: str, bearer: str) -> dict:
    """Turn INC-16 into the incident document.

    Sevline's `GET /api/incidents/:id` takes an ObjectId and nothing else -- it calls
    `isValidObjectId` and 404s on anything that is not one -- so a key has to be resolved
    through the list endpoint's free-text search first. That is Sevline's choice and a
    reasonable one (the key is a display label, the id is the identity), but it means every
    tool that starts from a key pays for one extra request.
    """
    found = get(f"/api/incidents?q={key}&limit=50", bearer)
    for incident in found.get("items", found.get("incidents", [])):
        if str(incident.get("key", "")).upper() == key:
            return incident
    raise SystemExit(f"no incident {key}")


def main(key: str) -> int:
    bearer = token()
    incident = resolve(key, bearer)
    incident_id = incident.get("id") or incident.get("_id")
    if not incident_id:
        raise SystemExit(f"{key} has no id")
    items = get(f"/api/incidents/{incident_id}/actions", bearer).get("items", [])
    if not items:
        print(f"{key}: no actions")
        return 0

    print(f"{key}  aiStatus={incident.get('aiStatus', '?')}")
    for action in items:
        params = ", ".join(f"{k}={v}" for k, v in (action.get("params") or {}).items())
        who = (action.get("decidedBy") or {}).get("name") or "-"
        print(
            f"  {action.get('id', '')}  {action.get('status', ''):<20} tier "
            f"{action.get('tier', '?')}  {action.get('actionType', '')}({params})"
        )
        print(f"      decided by {who}  v{action.get('version', '?')}")
        if action.get("decisionReason"):
            print(f"      reason: {action['decisionReason']}")
        result = action.get("result") or {}
        if result:
            print(f"      result: {json.dumps(result)[:300]}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: show_actions.py INC-14", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1].upper()))
