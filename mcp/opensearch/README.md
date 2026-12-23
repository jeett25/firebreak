# mcp-opensearch

Read-only MCP server over the OTel Demo's application logs in OpenSearch. Streamable HTTP on
port 9003 at `/mcp`, with `GET /health` beside it.

| Tool | What it answers |
|---|---|
| `search_logs` | the actual error messages, newest first, with trace ids to follow |
| `log_services` | which services are logging, and how many errors and warnings each has |
| `log_volume` | when it started and whether it is still happening, as counts over time |

Read-only is structural: `opensearch.py` has a fixed table of four read endpoints
(`_search`, `_count`, `_cat/indices`, `_mapping`), each pinned to one method, and `_request` takes
a key into that table rather than a URL. No write or admin path can be constructed.

Two things about this index are handled once, in `queries.py`, rather than in each tool: exact
filters must use the `.keyword` sub-field while full-text search must not, and severity is written
eight different ways by eight different logging libraries, so `level` filters on the OTel
`severity.number` instead.

`/health` never blocks on OpenSearch: the reachability probe gets 1.5s of the compose
healthcheck's 3s and reports `opensearch_reachable: false` when the node is too slow to answer, so
a starved index cannot mark this container unhealthy. Tool calls get 30s
(`OPENSEARCH_TIMEOUT_SECONDS`), measured against this lab's 400 MB-heap node, where a service
aggregation over ~15k documents can take 25s on a busy laptop.

```bash
make lab                       # OpenSearch only exists in the lab profile
make mcp-smoke S=opensearch    # calls every tool and prints the results
```

Built in Session 5. Spec: [PROJECT.md §4.1](../../docs/PROJECT.md).
Explainer: [EXPLAINERS.md](../../docs/EXPLAINERS.md).
