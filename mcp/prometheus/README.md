# mcp-prometheus

Read-only MCP server for PromQL queries, metric names and active alerts. Streamable HTTP on
port 9001 at `/mcp`, with `GET /health` beside it.

| Tool | What it answers |
|---|---|
| `query` | the value of an expression right now |
| `query_range` | how a value moved over a window, summarised to its shape |
| `list_metrics` | which metric names exist (substring filter) |
| `alerts` | what is firing or pending, newest first |

Read-only is structural: `prom.py` issues GET only, to a fixed table of five `/api/v1/*` paths.

```bash
make lab                       # Prometheus only exists in the lab profile
make mcp-smoke S=prometheus    # calls every tool and prints the results
```

Built in Session 5. Spec: [PROJECT.md §4.1](../../docs/PROJECT.md).
Explainer: [EXPLAINERS.md](../../docs/EXPLAINERS.md).
