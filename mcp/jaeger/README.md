# mcp-jaeger

Read-only MCP server for trace search, condensed span trees and service dependencies. Streamable
HTTP on port 9002 at `/mcp`, with `GET /health` beside it.

| Tool | What it answers |
|---|---|
| `search_traces` | which traces exist for a service, one summary line each |
| `get_trace` | one trace as a condensed span tree: errors, call path, timings |
| `service_dependencies` | who calls whom, with call counts and a `callers` index |
| `list_services` | which service and operation names exist (an unknown one is a 404) |

Read-only is structural: `jaeger.py` issues GET only, to a fixed table of five paths.

Jaeger 2.x serves its query API under `/jaeger/ui` and serves **only** the v3 API, where every
query parameter is prefixed `query.` and responses are OTLP JSON from a streaming gRPC gateway.
The one exception is `/api/dependencies`, still the old v1 shape. Both are handled in `jaeger.py`.

Condensing is the point: two `checkout` traces are 97 KB of raw OTLP JSON, and the same search
through this server is under 2 KB.

```bash
make lab                   # Jaeger only exists in the lab profile
make mcp-smoke S=jaeger    # calls every tool and prints the results
curl -s localhost:9002/health
```

Built in Session 5. Spec: [PROJECT.md §4.1](../../docs/PROJECT.md).
Explainer: [EXPLAINERS.md](../../docs/EXPLAINERS.md).
