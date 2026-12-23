# mcp-changes

Read-only MCP server for the change log and flagd flag state and history. Streamable HTTP on
port 9004 at `/mcp`, with `GET /health` beside it.

| Tool | What it answers |
|---|---|
| `recent_changes` | what changed in a window, newest first — ask for the window *ending* at the incident start |
| `flag_state` | every flag as it stands now, active ones first, with how long ago each moved |
| `flag_history` | one flag's recorded changes over a window |

Unlike the other tool servers, this one has to **create** the history it serves: nothing in the
lab records when a flag changed. A watcher started from the MCP `lifespan` polls the flagd file
every two seconds and appends a row to the `change_log` table whenever a flag's `defaultVariant`
differs from the last value recorded for it.

Read-only is therefore structural in two layers, both in `changelog.py`: `_SELECTS` and `_WRITES`
are the complete set of SQL this process sends, only `ChangeLogWriter` can reach `_WRITES`, and
only the watcher holds one — while every reader connection is opened `read_only`, so Postgres
itself refuses a write on the tools' sessions. No tool takes raw SQL. The flag file is mounted
`:ro`; only the remediation service may turn a flag on.

The table is created at startup with `CREATE TABLE IF NOT EXISTS` rather than a migration, because
Session 6 owns Firebreak's schema and its Alembic setup.

`/health` reports the flag file and Postgres as information, never as liveness, and it never opens
a connection of its own: the watcher pings Postgres every 30s and `/health` serves that answer with
a `database_checked_at`. Compose allows the check 3 seconds, and a connect on a loaded machine has
been measured at 5.

```bash
make lab                    # the flag file only exists once the lab has run
make mcp-smoke S=changes    # calls every tool and prints the results
curl -s localhost:9004/health | python3 -m json.tool
```

Built in Session 5. Spec: [PROJECT.md §4.1](../../docs/PROJECT.md).
Explainer: [EXPLAINERS.md](../../docs/EXPLAINERS.md).
