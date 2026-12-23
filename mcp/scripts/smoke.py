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


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "prometheus")))
