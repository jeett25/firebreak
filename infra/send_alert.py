#!/usr/bin/env python3
"""Post an Alertmanager-shaped webhook at Firebreak, to start a run without a real alert.

`make alert` calls this. It exists because the same payload written inline in the Makefile
needs four levels of shell and JSON quoting and is unreadable, and because the eval runner
(Session 10) wants the same payload builder.

    python3 infra/send_alert.py cart
    python3 infra/send_alert.py payment ServiceHighErrorRate --severity critical
    python3 infra/send_alert.py cart --resolved
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta


def payload(
    service: str, alertname: str, severity: str, *, resolved: bool, minutes_ago: int
) -> dict:
    started = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    alert = {
        "status": "resolved" if resolved else "firing",
        "labels": {
            "alertname": alertname,
            "service_name": service,
            "severity": severity,
        },
        "annotations": {"summary": f"{service} {alertname} is above its threshold"},
        "startsAt": started.isoformat(),
        # Alertmanager's own fingerprint is a hash of the labels. A stable one here is what
        # makes re-sending the same alert a duplicate rather than a second incident.
        "fingerprint": f"test-{service}-{alertname}".lower(),
    }
    if resolved:
        alert["endsAt"] = datetime.now(UTC).isoformat()
    return {
        "version": "4",
        # Alertmanager's groupKey format. Firebreak groups a run on this value.
        "groupKey": '{}:{alertname="%s", service_name="%s"}' % (alertname, service),
        "status": "resolved" if resolved else "firing",
        "alerts": [alert],
        "commonLabels": alert["labels"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", nargs="?", default="cart")
    parser.add_argument("alertname", nargs="?", default="ServiceHighErrorRate")
    parser.add_argument("--severity", default="critical")
    parser.add_argument("--resolved", action="store_true", help="Send a resolved alert.")
    parser.add_argument("--minutes-ago", type=int, default=3, help="When the alert started.")
    parser.add_argument("--url", default="http://localhost:8000/alerts/alertmanager")
    args = parser.parse_args()

    body = json.dumps(
        payload(
            args.service,
            args.alertname,
            args.severity,
            resolved=args.resolved,
            minutes_ago=args.minutes_ago,
        )
    ).encode()
    request = urllib.request.Request(
        args.url, data=body, headers={"content-type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            print(json.dumps(json.loads(response.read()), indent=2))
    except urllib.error.HTTPError as err:
        print(f"{args.url} answered {err.code}: {err.read().decode()[:500]}", file=sys.stderr)
        return 1
    except urllib.error.URLError as err:
        print(f"could not reach {args.url}: {err.reason}", file=sys.stderr)
        print("Is the stack up? `make up`", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
