#!/usr/bin/env python
"""Call every tool on one MCP server and print what comes back.

Deliberately written against **mcp 1.x**, the major version `langchain-mcp-adapters` pins, while
the servers run mcp 2.x. That makes this script a standing check that the version split works over
the wire, not only a demo that the tools answer.

    make mcp-smoke S=prometheus

Add a server's calls to PLANS as it is built.
"""

import asyncio
import json
import sys
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from mcp.types import TextContent

# name -> (url, [(tool, arguments, why), ...])
PLANS: dict[str, tuple[str, list[tuple[str, dict[str, Any], str]]]] = {
    "prometheus": (
        "http://mcp-prometheus:9001/mcp",
        [
            ("alerts", {}, "what is firing right now"),
            ("list_metrics", {"pattern": "span_metrics", "limit": 10}, "find the span metrics"),
            (
                "query",
                {"expr": "service:request_errors:ratio_rate2m", "max_series": 12},
                "current error ratio per service, from the recording rule",
            ),
            (
                "query_range",
                {
                    "expr": "service:request_errors:ratio_rate2m",
                    "start": "now-30m",
                    "max_series": 3,
                    "max_points": 8,
                },
                "how the error ratio moved over the last half hour",
            ),
            (
                "query_range",
                {
                    "expr": "sum by (service_name) (rate("
                    'traces_span_metrics_calls_total{span_kind="SPAN_KIND_SERVER"}[5m]))',
                    "start": "now-30m",
                    "max_series": 4,
                },
                "raw span metric, to show label handling and series capping",
            ),
            (
                "query",
                {"expr": "this is not promql("},
                "a bad expression must come back as a tool error",
            ),
            (
                "query_range",
                {"expr": "up", "start": "now", "end": "now-10m"},
                "a backwards window must be refused",
            ),
        ],
    ),
    "jaeger": (
        "http://mcp-jaeger:9002/mcp",
        [
            ("list_services", {}, "which services have traces at all"),
            (
                "list_services",
                {"service": "checkout", "limit": 8},
                "checkout's operations, server spans first, so the agent need not guess one",
            ),
            (
                "service_dependencies",
                {"lookback": "1h", "limit": 8},
                "who calls whom, with a callers index for walking upstream",
            ),
            (
                "search_traces",
                {"service": "checkout", "start": "now-30m", "limit": 3},
                "one summary line per trace: this is the cheap half of trace work",
            ),
            (
                "search_traces",
                {"service": "checkout", "start": "now-30m", "errors_only": True, "limit": 2},
                "the failing traces only, filtered here because Jaeger ignores its own filter",
            ),
            (
                "search_traces",
                {"service": "checkout", "start": "now-30m", "min_duration": "2s", "limit": 2},
                "the slow traces, filtered by Jaeger itself",
            ),
            (
                "search_traces",
                {"service": "no-such-service", "start": "now-30m"},
                "an unknown service is an empty result with a note, not a crash",
            ),
            (
                "get_trace",
                {"trace_id": "nope"},
                "an unknown trace must come back as a tool error",
            ),
            (
                "search_traces",
                {"service": "checkout", "start": "now", "end": "now-10m"},
                "a backwards window must be refused",
            ),
        ],
    ),
    "opensearch": (
        "http://mcp-opensearch:9003/mcp",
        [
            ("log_services", {"start": "now-30m", "limit": 15}, "who is logging and who is angry"),
            (
                "log_volume",
                {"level": "error", "start": "now-60m", "buckets": 12},
                "when the errors started and whether they are still happening",
            ),
            (
                "search_logs",
                {"level": "error", "start": "now-15m", "limit": 50},
                "the newest error lines, collapsed by repeated message",
            ),
            (
                "search_logs",
                {"service": "payment", "text": "charge request", "start": "now-30m", "limit": 20},
                "full-text search inside one service",
            ),
            (
                "search_logs",
                {"start": "yesterday afternoon"},
                "a time nobody can parse must come back as a tool error",
            ),
            (
                "log_volume",
                {"start": "now", "end": "now-10m"},
                "a backwards window must be refused",
            ),
        ],
    ),
    "changes": (
        "http://mcp-changes:9004/mcp",
        [
            ("flag_state", {"active_only": True}, "is a fault being injected right now"),
            ("flag_state", {"pattern": "payment"}, "the payment flags, with percentage variants"),
            ("flag_state", {"limit": 3}, "capping: 22 flags in the file, 3 returned"),
            (
                "recent_changes",
                {"before": "now", "within": "6h"},
                "what changed in the last six hours, baseline records excluded",
            ),
            (
                "recent_changes",
                {"before": "now", "within": "6h", "include_baseline": True, "limit": 2},
                "the startup baseline records, on request and capped",
            ),
            (
                "flag_history",
                {"flag": "paymentFailure", "since": "now-24h"},
                "the history of the flag the demo fault uses",
            ),
            (
                "recent_changes",
                {"before": "yesterday afternoon"},
                "an unparseable time must come back as a tool error",
            ),
            (
                "flag_history",
                {"since": "now", "until": "now-10m"},
                "a backwards window must be refused",
            ),
        ],
    ),
    # Every successful entry below is idempotent: re-running the whole block leaves the database
    # in the state one run leaves it in. create_incident reuses the open incident matching
    # `firebreak-mcp-sevline-smoke`, add_finding is a no-op on a repeated finding_id,
    # propose_action is a no-op on a repeated idempotencyKey, and write_postmortem_draft is
    # skipped by the server when the stored draft is already identical. The two failures write
    # nothing: the first never leaves the MCP boundary, the second is refused by Sevline.
    # INC-7 is the throwaway incident this check opens. If someone closes it, the first run
    # after that opens a new one and the INC-7 references below must be renumbered.
    "sevline": (
        "http://mcp-sevline:9005/mcp",
        [
            ("list_incidents", {"status": "open"}, "what is already being worked on"),
            ("get_incident", {"incident": "INC-3"}, "the incident state an agent would read first"),
            (
                "get_incident",
                {"incident": "INC-1", "max_findings": 2, "max_events": 2},
                "a capped read must report what it dropped",
            ),
            ("list_actions", {"incident": "INC-3"}, "what has already been proposed"),
            (
                "get_action",
                {"action_id": "6b2a90b2ff74326a5c095e07"},
                "the seeded tier-2 proposal awaiting a human decision",
            ),
            (
                "create_incident",
                {
                    "title": "mcp-sevline smoke check",
                    "severity": "SEV4",
                    "services": ["cart"],
                    "description": (
                        "Opened by the mcp-sevline smoke check. Safe to resolve and close."
                    ),
                    "alert_fingerprint": "firebreak-mcp-sevline-smoke",
                },
                "the same fingerprint reuses the open incident instead of opening a second",
            ),
            (
                "add_finding",
                {
                    "incident": "INC-7",
                    "finding_id": "smoke-evidence-1",
                    "kind": "evidence",
                    "title": "mcp-sevline smoke check reached Sevline",
                    "body": (
                        "Posted by the smoke check to prove the write path and its idempotency."
                    ),
                    "agent": "smoke",
                    "confidence": 0.5,
                    "data": {"check": "mcp-sevline"},
                },
                "re-posting the same finding_id changes nothing",
            ),
            (
                "propose_action",
                {
                    "incident": "INC-7",
                    "idempotency_key": "mcp-sevline-smoke-noop",
                    "action_type": "noop",
                    "tier": 0,
                    "rationale": (
                        "Tier 0 no-op proposed by the mcp-sevline smoke check. It "
                        "changes nothing and needs no approval."
                    ),
                    "params": {"check": "mcp-sevline"},
                    "evidence_refs": ["smoke-evidence-1"],
                    "blast_radius": "none",
                    "undo_plan": "nothing to undo",
                    "dry_run": {"wouldDo": "nothing"},
                },
                "a tier 0 proposal auto-approves and never asks a human twice",
            ),
            (
                "write_postmortem_draft",
                {
                    "incident": "INC-7",
                    "summary": "The mcp-sevline smoke check ran and wrote to Sevline.",
                    "root_cause": (
                        "Nothing broke. This incident exists only to exercise the agent write path."
                    ),
                    "impact": "None.",
                    "action_items": [
                        {
                            "title": "Close this incident when you are done testing",
                            "owner": "",
                            "done": False,
                        }
                    ],
                },
                "an identical draft is not written again",
            ),
            (
                "add_finding",
                {
                    "incident": "INC-7",
                    "finding_id": "smoke-bad",
                    "kind": "evidence",
                    "title": "this should never be written",
                    "agent": "smoke",
                    "confidence": 1.5,
                },
                "a confidence above 1 must be refused",
            ),
            (
                "add_finding",
                {
                    "incident": "INC-1",
                    "finding_id": "smoke-closed",
                    "kind": "evidence",
                    "title": "writing to a closed incident",
                    "agent": "smoke",
                },
                "a write to a closed incident must come back as a tool error",
            ),
        ],
    ),
}


def render(result: Any) -> str:
    if result.structuredContent is not None:
        return json.dumps(result.structuredContent, indent=2)
    return "\n".join(b.text for b in result.content if isinstance(b, TextContent))


async def main(name: str) -> int:
    if name not in PLANS:
        print(f"unknown server {name!r}. Known: {', '.join(sorted(PLANS))}", file=sys.stderr)
        return 2
    url, calls = PLANS[name]

    print(f"=== {name} at {url} (client mcp 1.x) ===\n")
    async with streamablehttp_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            print(f"server      : {init.serverInfo.name} {init.serverInfo.version}")
            print(f"protocol    : {init.protocolVersion}")
            print(f"instructions: {len((init.instructions or '').splitlines())} lines\n")

            listed = await session.list_tools()
            print(f"--- {len(listed.tools)} tools ---")
            for tool in listed.tools:
                read_only = (tool.annotations and tool.annotations.readOnlyHint) or False
                args = ", ".join(tool.inputSchema.get("properties", {}))
                print(f"  {tool.name:<12} read_only={str(read_only):<5} ({args})")

            failures = 0
            for tool, arguments, why in calls:
                print(f"\n--- {tool}: {why} ---")
                print(f"    args: {json.dumps(arguments)}")
                result = await session.call_tool(tool, arguments)
                body = render(result)
                print(f"    isError={result.isError}  {len(body)} chars")
                lines = body.splitlines()
                # The caps and the note sit at the END of the object, and they are the whole point
                # of this server, so never let a display cut hide them.
                if len(lines) > 44:
                    shown = lines[:36] + [f"    ... {len(lines) - 44} lines ..."] + lines[-8:]
                else:
                    shown = lines
                print("\n".join("    " + line for line in shown))
                # The last two entries in every plan are deliberate failures.
                expected_error = why.endswith(("tool error", "refused"))
                if result.isError is not expected_error:
                    failures += 1
                    print(f"    !! expected isError={expected_error}")

    print(f"\n=== {len(calls)} calls, {failures} unexpected ===")
    return 1 if failures else 0


async def run_all() -> int:
    """Every server in turn. One failing server does not stop the others: the point of a full run
    is to find out which of the five are broken, not just the first."""
    failures = {}
    for name in PLANS:
        try:
            if code := await main(name):
                failures[name] = f"exit {code}"
        except Exception as exc:  # noqa: BLE001 - a dead server must not hide the rest
            failures[name] = f"{type(exc).__name__}: {exc}"
            print(f"\n!! {name} raised {type(exc).__name__}: {exc}")
        print()
    print("=" * 72)
    for name in PLANS:
        print(f"  {name:<12} {failures.get(name, 'ok')}")
    print(f"{len(PLANS) - len(failures)}/{len(PLANS)} servers clean")
    return 1 if failures else 0


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "all"
    raise SystemExit(asyncio.run(run_all() if target == "all" else main(target)))
