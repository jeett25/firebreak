# mcp-sevline

The agent's write path into Sevline, the incident tracker humans use. Streamable HTTP on port
9005 at `/mcp`, with `GET /health` beside it.

| Tool | What it does |
|---|---|
| `list_incidents` | find an incident, or check nothing covers this outage already |
| `get_incident` | one incident's state: status, services, findings, open proposals |
| `list_actions` | what has already been proposed on an incident, and its status |
| `get_action` | one action request in full, including whether a human approved it |
| `create_incident` | open an incident (idempotent on `alert_fingerprint`) |
| `add_finding` | post one piece of evidence or a hypothesis (idempotent on `finding_id`) |
| `propose_action` | propose a fix for a responder to decide (idempotent on `idempotency_key`) |
| `write_postmortem_draft` | store Firebreak's draft postmortem |

This is the only tool server that writes, so the boundary is exact and it is one table:
`sevline.py`'s `_ROUTES` is the complete set of requests the process can issue, each tagged with
the Sevline capability it spends, and an import-time check rejects any route outside the `agent`
role in `packages/shared/src/roles.js`. There is deliberately no tool for moving an incident's
status, taking command, deciding an action or writing the final postmortem — those are the human
responder's, and offering them as tools that 403 would just waste the agent's steps.

```bash
make up                      # sevline-api must be healthy first
make token                   # issues the agent service token into infra/.env
make mcp-smoke S=sevline     # calls every tool and prints the results
```

Built in Session 5. Spec: [PROJECT.md §7.3](../../docs/PROJECT.md).
Explainer: [EXPLAINERS.md](../../docs/EXPLAINERS.md).
