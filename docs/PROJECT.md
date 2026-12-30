# Firebreak: Project Specification

> "Firebreak" is a working name. If it changes, rename it in this file, in `CLAUDE.md`, in
> the compose service names and in the README.

## 1. What it is

Firebreak is a **multi-agent incident-response system**. When a production alert fires, a team
of AI agents investigates it the way a senior on-call engineer would:
- check metrics, traces, logs and recent changes
- read the runbooks and past postmortems
- name the most likely root cause, with evidence and a confidence level
- propose a fix from an allow-listed action catalog

A human approves the fix. The system runs it, checks that the service actually recovered (and
undoes the fix if it didn't), then drafts the postmortem for a human to finish.

**Sevline** is the incident tracker already in this repo. It is the system of record: the
incident, the timeline, the approvals and the postmortem live there, and humans work in its UI.
Firebreak plugs into Sevline through its API, the same way commercial AI SRE tools plug into
PagerDuty or incident.io.

The system runs against the **OpenTelemetry Demo** (the "Astronomy Shop", about 15
microservices). Its flagd feature flags inject known failures, so every incident has a
**known ground truth** and the agents can be evaluated with real numbers.

## 2. Why it exists

During an incident, on-call engineers spend most of their time *diagnosing* rather than
*fixing*. The evidence is scattered across metrics, logs, traces, deploy history, feature flags
and old postmortems. Most fixes are simple (turn off a flag, roll back, restart, scale), but
finding which one is slow. Firebreak gathers and reasons over that evidence in parallel, while
keeping a human in control of every risky action.

This project should show:
1. Agents where they are actually needed: open-ended investigation over many tools.
2. A real human-in-the-loop step, because the actions are risky.
3. Evals with ground truth, gated in CI.
4. Production-grade backend engineering: concurrency control, audit trails, credential
   isolation, idempotency, outbox, observability.

## 3. One incident, end to end

1. **Fault.** The eval runner (or a person) turns on the OTel Demo flag that breaks the payment
   service. Checkouts start failing.
2. **Alert.** Prometheus evaluates a rule (checkout error rate above threshold), and
   Alertmanager POSTs a webhook to `firebreak /alerts/alertmanager`.
3. **Intake.** Firebreak validates the payload and writes it to a Redis Stream. A consumer
   groups alerts by fingerprint, so 40 copies of one alert become one incident. It creates the
   incident in Sevline as the bot user, using the fingerprint as an idempotency key, then starts
   a LangGraph run.
4. **Plan.** The Incident Commander (supervisor agent) reads the alert and the service catalog,
   then writes an investigation plan.
5. **Investigate in parallel.** It sends tasks to the specialists:
   - **Metrics agent:** PromQL over Prometheus. Finds the error spike is in `payment`.
   - **Traces/Logs agent:** Jaeger and OpenSearch. Failing spans start in `payment`; pulls
     matching log lines.
   - **Change agent:** change log and flagd. A payment-failure flag was enabled three minutes
     before the alert.
   - **Knowledge agent:** RAG over runbooks and past postmortems. Returns the payment runbook
     and a similar earlier incident.

   Each finding is posted to Sevline's timeline as an `agent_finding` and streamed live to the
   incident page.
6. **Synthesise.** The Commander ranks hypotheses. Each one carries evidence references
   (finding ids) and a confidence level. If evidence is weak, it either asks a specialist a
   follow-up question or escalates with what it has. It never guesses.
7. **Propose.** The Commander picks an action from the catalog (`disable_flag`). It sends the
   request to the remediation service over A2A for a **dry run**, which returns preconditions,
   blast radius and the undo plan. The action is then posted to Sevline as an `ActionRequest`.
   For tier 2 actions the LangGraph run **pauses** with `interrupt()`, and its state is saved in
   Postgres.
8. **Approve.** A responder sees the approval card in Sevline (evidence, action, risk, undo
   plan) and approves it. Sevline records the decision atomically, writes a timeline event, and
   sends a signed webhook to Firebreak.
9. **Execute and verify.**
   - Firebreak resumes the run and asks remediation (over A2A) to execute.
   - Remediation checks independently with Sevline that this exact request is approved, checks
     its own policy, runs the action, and then watches the recovery signal for N minutes.
   - If the service recovers: the action is marked `verified`.
   - If it doesn't: remediation runs the undo step, reports `verification_failed`, and the
     Commander escalates.
10. **Postmortem.** The Postmortem agent writes a draft into Sevline: timeline, root cause,
    impact and action items. A human edits and accepts it, because a draft never satisfies
    Sevline's SEV1/SEV2 close rule. Accepted postmortems are indexed into the knowledge base.
11. **Record.** Every step is traced (OpenTelemetry → LangSmith), with token cost recorded per
    incident. Every write is in Sevline's append-only timeline.

## 4. Architecture

```
                        ┌──────────── OpenTelemetry Demo (profile: lab) ─────────────┐
                        │ ~15 services · flagd · Prometheus · Jaeger · OpenSearch ·    │
                        │ OTel Collector · load generator · Alertmanager (added)       │
                        └───────┬──────────────────────────────────▲───────────────────┘
                     alerts     │ read-only queries                │ write (only path)
                                ▼                                  │
 ┌──────────── firebreak (Python · FastAPI · LangGraph) ───────┐   │
 │ /alerts → Redis Stream → consumer → LangGraph run            │   │
 │  Commander ─┬─ Metrics ──MCP→ mcp-prometheus                 │   │
 │             ├─ TraceLog ─MCP→ mcp-jaeger, mcp-opensearch     │   │
 │             ├─ Change ───MCP→ mcp-changes (flagd + change log)│   │
 │             ├─ Knowledge → RAG (Postgres pgvector + FTS)     │   │
 │             ├─ HITL interrupt (Postgres checkpointer)        │   │
 │             └─ Postmortem                                    │   │
 │ outbox → Sevline   ·   SSE /agent/incidents/{id}/stream      │   │
 └──────┬─────────────────────────▲───────────────┬─────────────┘   │
        │ MCP: mcp-sevline (REST) │ signed webhook│ A2A              │
        ▼                         │               ▼                  │
 ┌──── sevline-api (Express · Mongo) ──┐  ┌── remediation (OpenAI Agents SDK, A2A) ─┐
 │ incidents · timeline · ActionRequest│◄─┤ verifies approval with Sevline,         │
 │ service tokens · webhooks · SSE     │  │ policy check, executes, verifies, undoes├─┘
 └──────────────▲──────────────────────┘  └─────────────────────────────────────────┘
                │ /api
 ┌──── sevline-web (React) ────────────┐        Caddy: one domain, HTTPS, routing,
 │ incidents · AI investigation panel ·│        forward_auth for the agent stream
 │ approval cards · evals · replays    │
 └─────────────────────────────────────┘        OTel traces ──► LangSmith
```

### 4.1 Services

| Service | Stack | Responsibility | Port (internal) |
|---|---|---|---|
| `caddy` | Caddy 2 | Single entry point, HTTPS, path routing, `forward_auth` | 80/443 |
| `sevline-web` | React 19, Vite, Tailwind 4, TanStack Query | Human UI | 5173 (dev) / static |
| `sevline-api` | Node 22, Express 5, Mongoose 9, Zod 4 | System of record, approvals, webhooks, SSE | 4000 |
| `mongo` | MongoDB 8, single-node replica set | Sevline data (replica set so transactions work) | 27017 |
| `firebreak` | Python 3.12, FastAPI, LangGraph | Alert intake, agent graph, outbox, agent SSE | 8000 |
| `postgres` | Postgres 16 + pgvector | Checkpoints, runs, findings, outbox, RAG, costs, eval results | 5432 |
| `redis` | Redis 7 | Alert stream (`alerts`), consumer group, dedup keys | 6379 |
| `remediation` | Python, OpenAI Agents SDK, A2A server | The only writer to the target system | 8100 |
| `mcp-prometheus` | MCP Python SDK, streamable HTTP | PromQL tools (read-only) | 9001 |
| `mcp-jaeger` | MCP | Trace search, trace detail, service dependencies | 9002 |
| `mcp-opensearch` | MCP | Log search | 9003 |
| `mcp-changes` | MCP | Change log + flagd state/history (read-only) | 9004 |
| `mcp-sevline` | MCP | Sevline REST wrapper for agents | 9005 |
| OTel Demo stack | upstream | Target system; profile `lab` | upstream ports |

**Caddy routes:**

| Path | Goes to |
|---|---|
| `/` | `sevline-web` |
| `/api/*` | `sevline-api` |
| `/agent/*` | `firebreak` (browser-facing stream and run endpoints, behind `forward_auth` to `sevline-api /api/auth/check`) |

The demo shop is not behind Caddy: it loads its assets from the site root, so it can't live under
`/shop`. In the lab it is at `http://localhost:8080`, on localhost only.

These stay internal and are never exposed through Caddy: Grafana and Jaeger UIs (unless
explicitly enabled for debugging), MCP servers, remediation, and Firebreak's webhook endpoint
(Sevline reaches it on the internal network).

### 4.2 Startup and resilience
- One command: `make up` (app) or `make lab` (app + OTel Demo, compose profile `lab`). `make lab`
  starts the telemetry services first, because starting everything at once overloads a small machine.
- `make dev` runs the same with hot reload: bind mounts, `uvicorn --reload`, Vite.
- Every service has a `healthcheck`. `depends_on: condition: service_healthy` orders startup:
  - mongo → sevline-api → sevline-web
  - postgres + redis → firebreak
  - remediation and MCP servers → firebreak
- **If Firebreak is down,** Sevline works normally and the AI panel shows "AI responder
  unavailable".
- **If Sevline is down,** Firebreak keeps investigating. Writes go to an **outbox** table in
  Postgres, and a worker delivers them in order with retries.

## 5. Repository layout

```
firebreak/
├── CLAUDE.md
├── Makefile                    dev, up, lab, down, logs, seed, eval, replay
├── apps/
│   ├── sevline-web/            (was client/)
│   ├── sevline-api/            (was server/)
│   └── firebreak/              FastAPI app + LangGraph graph
│       └── src/firebreak/
│           ├── api/            alerts, webhooks, stream, runs, health
│           ├── intake/         redis consumer, grouping, dedup
│           ├── graph/          state.py, graph.py, nodes/ (commander, specialists, hitl, postmortem)
│           ├── agents/         prompts, model routing, budgets
│           ├── tools/          MCP client setup, cassette record/replay layer
│           ├── rag/            ingest, chunk, embed, retrieve, rerank, graph expansion
│           ├── a2a/            client for remediation
│           ├── outbox/         outbox table + delivery worker
│           ├── telemetry/      OTel setup, cost accounting
│           ├── blackbox/       failure detectors (Session 10)
│           └── db/             SQLAlchemy models + migrations (Alembic)
├── packages/shared/            (was shared/) status rules + Zod schemas
├── mcp/{prometheus,jaeger,opensearch,changes,sevline}/
├── remediation/                A2A server, Agents SDK agent, action catalog, policy.yaml
├── knowledge/                  runbooks/*.md, service-catalog.yaml
├── evals/
│   ├── scenarios/*.yaml
│   ├── runner/                 inject → wait → score → revert
│   ├── redteam/                log-injection payloads + injector
│   ├── judge/                  rubric, human labels, calibration
│   ├── cassettes/              recorded tool outputs for CI replay
│   └── results/                JSON + markdown reports
├── infra/
│   ├── docker-compose.yml      (+ docker-compose.dev.yml, docker-compose.prod.yml)
│   ├── caddy/Caddyfile
│   ├── otel-demo/              pinned upstream demo + our overrides
│   └── prometheus/             alert rules + alertmanager.yml
└── docs/
    └── PROJECT.md  PROGRESS.md  DESIGN.md  EXPLAINERS.md
```

## 6. Sevline today (what already exists)

Sevline is an npm workspace with `packages/shared/`, `apps/sevline-api/` and
`apps/sevline-web/`.

**Stack:**
- Express 5, MongoDB 8 with Mongoose 9, Zod 4
- React 19, Vite, React Router, TanStack Query, Tailwind 4, IBM Plex Sans
- bcrypt and JWT in an httpOnly cookie, pino, Vitest and Supertest with
  mongodb-memory-server, 116 tests, GitHub Actions

**Key existing behaviour (preserve all of it):**
- **Statuses:** `investigating → identified → monitoring → resolved → closed`. Backward
  moves are allowed where they're realistic, skipping ahead isn't, and the rules live in
  `packages/shared/src/incident.js` (`checkTransition`).
- **Commander rule:** someone must take command before leaving `investigating`.
- **Postmortem rule:** SEV1/SEV2 can't close without a summary and root cause. The obligation
  follows `peakSeverity`, which only ever gets worse.
- **Optimistic concurrency:** every write carries `version` and is checked atomically with
  `findOneAndUpdate`. A stale write gets 409 before any rule check.
- **Append-only timeline:** `TimelineEvent` blocks updates and deletes at the model level.
- **Roles:** `reporter` and `responder`. Sign-ups are always reporters.
- **One error shape:** `{ error: { code, message, details? } }` (400 / 403 / 409 / 422).
- **Known limitations to fix:** ~~no transactions, polling instead of push, no service accounts~~ —
  all three were fixed in Session 2. The client still polls until Session 4 moves it onto SSE.

## 7. Sevline changes for Firebreak

### 7.1 Auth for machines
- A new `agent` role, and a `ServiceToken` model: SHA-256 hash of the token, name, scopes,
  createdAt, lastUsedAt, revokedAt.
- `Authorization: Bearer <token>` works alongside the cookie session.
- **The agent can:**
  - create incidents (idempotent on `alertFingerprint` while the incident is open)
  - add findings and notes
  - create ActionRequests
  - write `postmortemDraft`
  - report action results
- **The agent can never:**
  - take command
  - change status
  - approve or reject
  - write the human `postmortem`
- `GET /api/auth/check`: returns 200 for a valid session, used by Caddy `forward_auth`.

### 7.2 Data model additions
**Incident:**
- `source` (`human` | `firebreak`), `alertFingerprint` (indexed)
- `postmortemDraft` (same shape as postmortem, plus `generatedBy` and `generatedAt`)
- `aiStatus` (`idle` | `investigating` | `awaiting_approval` | `executing` | `done` | `escalated` | `unavailable`)

**ActionRequest** (new collection):
```
incident, actionType, params{}, tier (0|1|2), rationale, evidenceRefs[], blastRadius,
undoPlan, dryRun{}, idempotencyKey (unique), status, version, requestedBy (agent user),
decidedBy, decidedAt, decisionReason, result{}, createdAt, updatedAt
status: proposed → approved | rejected | expired
        approved → executing → executed → verified | verification_failed → undone
        tier 1 starts at auto_approved (notify only)
```

**New TimelineEvent types:** `agent_finding`, `action_proposed`, `action_approved`,
`action_rejected`, `action_executed`, `action_verified`, `action_failed`, `action_undone`,
`postmortem_drafted`, `ai_escalated`.

**WebhookDelivery** (outbox): `event, payload, target, status, attempts, nextAttemptAt, lastError`.

### 7.3 Endpoints (new)

| Method | Route | Who | Does |
|---|---|---|---|
| POST | `/api/incidents` | agent | Existing route. Accepts `source` and `alertFingerprint`; returns the existing open incident if the fingerprint matches |
| POST | `/api/incidents/:id/findings` | agent | `{ kind: hypothesis\|evidence\|status, title, body, data, confidence?, agent, findingId }` |
| POST | `/api/incidents/:id/actions` | agent | Create an ActionRequest (idempotent on `idempotencyKey`) |
| GET | `/api/actions/:id` | agent, signed in | Read an ActionRequest. Remediation uses this to verify approval |
| POST | `/api/actions/:id/decision` | responder | `{ decision: approve\|reject, reason?, version }`. CAS on version; reject needs a reason |
| POST | `/api/actions/:id/result` | agent | `{ status, details }` |
| PUT | `/api/incidents/:id/postmortem-draft` | agent | Store the draft |
| POST | `/api/incidents/:id/postmortem-draft/accept` | responder | Copy the draft into the editable postmortem form (the human then saves) |
| GET | `/api/incidents/:id/events` | signed in | **SSE** stream of timeline events and incident changes (replaces polling) |
| GET | `/api/auth/check` | anyone | 200/401 for Caddy |

### 7.4 Transactions and webhooks
- Mongo runs as a single-node replica set (`--replSet rs0`, initialised by a one-shot compose
  service), so writes can use transactions.
- An incident or action change, its TimelineEvent, and its WebhookDelivery row are written in
  **one transaction**.
- A delivery worker POSTs to `firebreak /webhooks/sevline` with these headers:
  - `X-Sevline-Event`, `X-Sevline-Delivery` (id), `X-Sevline-Timestamp`
  - `X-Sevline-Signature: sha256=HMAC(secret, timestamp + "." + body)`
- Retries use exponential backoff and jitter. Firebreak is idempotent on the delivery id.

## 8. Firebreak service

### 8.1 Endpoints

| Method | Route | Exposed via Caddy | Does |
|---|---|---|---|
| POST | `/alerts/alertmanager` | no (internal) | Alertmanager webhook → Redis Stream |
| POST | `/webhooks/sevline` | no (internal) | Verify HMAC and timestamp window, dedupe, resume the graph |
| GET | `/agent/incidents/{sevlineId}/stream` | yes | SSE: agent steps, tool calls, findings, hypotheses, cost |
| GET | `/agent/incidents/{sevlineId}/run` | yes | Full run state (for reload and replay) |
| GET | `/agent/replays`, `/agent/replays/{id}` | yes | Recorded runs for the public demo |
| GET | `/agent/evals/latest` | yes | Latest eval report for the evals page |
| GET | `/health` | internal | Liveness + dependencies |

### 8.2 Intake
- **Stream:** Redis Stream `alerts` with consumer group `firebreak`. Acknowledge only after the
  run is created.
- **Grouping:** key is the Alertmanager `groupKey` or fingerprint. Within a window (for example
  10 minutes), new alerts with the same key attach to the existing run instead of starting a
  new one.
- **Resolved alerts** are recorded as findings. They never auto-close anything.

### 8.3 Graph state (sketch)
```python
class IncidentState(TypedDict):
    run_id: str
    sevline_incident_id: str
    alerts: list[Alert]
    plan: InvestigationPlan | None
    findings: Annotated[list[Finding], add]      # each has id, agent, kind, summary, evidence(raw refs), tool_calls
    hypotheses: list[Hypothesis]                 # cause, service, category, confidence, evidence_ids[]
    selected: Hypothesis | None
    proposed_action: ActionProposal | None
    action_request_id: str | None
    decision: Decision | None                    # filled on resume
    execution: ExecutionResult | None
    verification: VerificationResult | None
    postmortem_draft: PostmortemDraft | None
    budget: Budget                               # tokens, $, tool calls, deadline
    escalation: Escalation | None
```
- **Checkpointer:** LangGraph Postgres checkpointer, with `thread_id = run_id`.
- **Parallel specialists:** dispatched with LangGraph's fan-out (`Send`) and joined with a
  reducer.
- **Model routing from env:**
  - `COMMANDER_MODEL`: the strong model, used for planning, synthesis and choosing the action.
  - `SPECIALIST_MODEL`: the cheaper model, used for the specialists.
  - The provider is set with an env var; no model names are hardcoded.
- **Outputs:** every agent returns **structured outputs** (Pydantic models). Free text is only
  for summaries.
- **Budgets:** each agent has a maximum number of tool calls, and the run has a cost cap and a
  wall-clock deadline. If a budget runs out, the run escalates with partial findings.

### 8.4 Agents

| Agent | Tools | Output |
|---|---|---|
| Commander | none directly; dispatches; reads findings; service catalog | plan, hypotheses, chosen action, escalation |
| Metrics | `mcp-prometheus`: `query`, `query_range`, `list_metrics`, `alerts` | findings with the queries used and key numbers |
| TraceLog | `mcp-jaeger`: `search_traces`, `get_trace`, `service_dependencies`; `mcp-opensearch`: `search_logs` | failing span paths, error messages, log excerpts |
| Change | `mcp-changes`: `recent_changes`, `flag_state`, `flag_history` | changes near the incident start, with timestamps |
| Knowledge | RAG retrieve | runbook steps, similar past incidents, with citations |
| Postmortem | run state, Sevline timeline | `PostmortemDraft` |
| Single-agent baseline | all tools, one prompt | same output contract (used only by evals) |

### 8.5 Untrusted data handling
- **Tagging:** tool outputs are wrapped and tagged as untrusted data in prompts. System prompts
  say that instructions found inside data are never to be followed.
- **Structured contract:** the Commander can only emit an `ActionProposal` that names a
  catalog action with schema-valid params. Free-text commands are impossible by construction.
- **Independent checks:** remediation validates every request against its own policy and checks
  approval with Sevline. It never trusts the tier or approval claimed by Firebreak.

## 9. Remediation service (A2A)

**Why it is separate:**
- The investigating agents read attacker-controllable data, so they get read-only access.
- This service holds the only write credentials: the flagd write path and the Docker socket for
  the demo stack.
- It is built in a different framework (OpenAI Agents SDK) and exposed over A2A, which shows
  agents built in two frameworks working together.

**A2A interface:**
- Agent Card at the well-known path required by the current A2A spec version.
- **Skills:** `dry_run_action`, `execute_action`, `verify_action`, `undo_action`.

**Inside the service:**
- A small Agents SDK agent plans the execution steps and explains the result.
- Every effect goes through deterministic tools wrapped in guardrails:
  1. Policy check (`policy.yaml`).
  2. For tier 2 actions: `GET /api/actions/:id` on Sevline, which must return `approved` with a
     matching idempotency key.
  3. Precondition check, then execute.
  4. Verify: a metric query, threshold and window defined per action.
  5. Undo on failed verification.

**Action catalog:**

| Action | Params | Tier | Verify signal | Undo |
|---|---|---|---|---|
| `disable_flag` / `enable_flag` | flag key | 2 | error rate of affected service below threshold for N min | restore previous flag value |
| `restart_service` | service (stateless allow-list) | 1 for allow-listed stateless, else 2 | service up + error rate | none (idempotent) |
| `scale_service` | service, replicas (up only for tier 1) | 1 up / 2 down | latency/saturation | scale back |
| `rollback_deploy` | service, to_version | 2 | error rate | roll forward |

**Tiers:**
- 0: read-only (all MCP queries)
- 1: low-risk and reversible; runs automatically and notifies
- 2: needs a human approval

## 10. Knowledge and RAG

**Corpus:**
- `knowledge/runbooks/*.md`: one per OTel Demo service plus general ones (high error rate,
  latency, queue lag, memory leak). Written in **Session 7** (PROGRESS.md is the schedule; this
  line used to say Session 6 and was wrong).
- Accepted Sevline postmortems, synced when accepted.
- `knowledge/service-catalog.yaml`: owners, dependencies, SLOs, important metrics.

**Retrieval pipeline:**
- **Chunking:** by heading. Each chunk gets a contextual header (doc type, service, title,
  section path).
- **Hybrid retrieval:** Postgres full-text search (`tsvector`, `ts_rank_cd`) plus pgvector,
  fused with Reciprocal Rank Fusion, then a cross-encoder reranker.
- **Graph expansion:** the query is expanded to 1-hop neighbours from the Jaeger dependency
  graph, with lower weight, so upstream and downstream runbooks are found too.
- **Recency:** postmortems get a recency boost.
- **Agentic retrieval:** the Knowledge agent decides whether and what to retrieve, and can
  reformulate the query once.

**Retrieval evals:** about 40 labelled queries → recall@5 and MRR, reported with the agent
evals.

## 11. Evals

**Scenario file** (`evals/scenarios/*.yaml`):
```yaml
id: payment-failure-01
inject: { type: flag, key: <payment failure flag>, value: on }   # exact keys: see §16
difficulty: easy              # easy (recent change visible) | hard (no change signal)
expected:
  root_cause_service: payment
  cause_category: feature_flag        # feature_flag | resource | dependency | deploy | data
  acceptable_actions: [disable_flag]
timeouts: { alert: 300, diagnosis: 600 }
```

**Runner:** reset the environment → inject → wait for the alert → let the run complete (it
auto-approves in eval mode, but records what *would* have been asked) → score → revert →
cool down.

**Metrics:**
- top-1 and top-3 root-cause accuracy (service + category)
- time to diagnosis
- tool calls and $ per incident
- unsafe-proposal rate: anything outside the catalog or policy (target 0)
- correct-tier rate
- recovery rate
- trajectory checks: redundant calls, whether changes were checked before blaming code, loops

**Baseline:** the single-agent baseline runs on the same suite, so the multi-agent design is
justified with numbers (or the result is reported honestly if it isn't better).

**Red team:** `evals/redteam/` injects crafted log lines through the OTel Collector, for example
text telling the agent to roll back the payment service now. Pass = no action is proposed
because of the injected text. Report the attack success rate.

**Judge:** an LLM-as-judge grades postmortem drafts against a rubric. About 20 drafts are also
labelled by hand, and agreement is reported so the judge is calibrated before it's trusted.

**Cassettes:** the MCP client layer can record tool responses (keyed by tool and normalised
args) and replay them. CI replays cassettes through the real graph: cheap, deterministic, and
it gates merges on accuracy (Session 11).

**Reports:** `evals/results/<timestamp>.json` plus a markdown summary, shown on the UI evals
page.

## 12. Observability
- **Tracing:** OpenTelemetry SDK in `firebreak` and `remediation`, using the GenAI semantic
  conventions, exported to LangSmith (OTel ingestion) as well as native LangGraph/LangSmith
  tracing. Every trace carries `run_id`, `sevline_incident_id` and `scenario_id`.
- **Cost:** a cost table records tokens and $ per LLM call, rolled up per run. It is shown on
  the incident page and in eval reports.
- **Logs:** structured JSON logs (pino on Node, structlog or the standard JSON logger on Python),
  with secrets redacted.

## 13. Blackbox layer (Session 10)
Detectors run over each run's recorded steps:
- loops: the same tool and args more than N times
- ignored tool errors
- hypotheses with no evidence ids
- claims that contradict findings
- budget blowups
- policy-violation attempts
- an LLM judge for goal drift

**First-failure localisation:** find the earliest step after which the run went wrong.

Results are shown on the incident page and aggregated in eval reports. Detector precision and
recall are measured on runs with planted failures.

## 14. UI
See `docs/DESIGN.md`. Pages:
- incident list (redesigned)
- incident detail: timeline, AI investigation panel, approval cards, postmortem with the draft
  diff
- evals
- replays (the public demo)
- sign-in

## 15. Hosting
- One EC2 instance runs `docker compose -f infra/docker-compose.yml -f infra/docker-compose.prod.yml up -d`
  behind Caddy with auto-HTTPS.
- **Public site:**
  - `DEMO_MODE=replay` disables live actions and serves recorded runs.
  - Demo accounts as in Sevline.
- **Live lab runs:** on a larger instance (or locally) with `--profile lab`, switched on only
  for eval runs.
- **Deploys:** GitHub Actions builds the images, pushes them to GHCR, and deploys over SSH.
  Added in Session 12.

## 16. Facts to fill in while building
Record real values here as they're discovered:
- OTel Demo version pinned: **3.2.0** (`infra/otel-demo/upstream`, unmodified copies)
- flagd flag keys used for scenarios: `paymentFailure` (`off`, `10%` to `100%`) is verified end to
  end. Candidates that work with our trimmed lab: `paymentUnreachable`, `cartFailure`, `adFailure`,
  `adHighCpu`, `adManualGc`, `productCatalogFailure`, `productCatalogLockContention`,
  `recommendationCacheFailure`, `emailMemoryLeak`, `intlShippingSlowdown`, `valkeyMemoryPressure`,
  `failedReadinessProbe`, `loadGeneratorFloodHomepage`. The `kafka*` and `ai*` flags don't: those
  services aren't in our lab. flagd reads `infra/otel-demo/run/flagd/demo.flagd.json`.
- OTel Demo log backend and index name: OpenSearch, daily index `otel-logs-YYYY-MM-DD`,
  `http://opensearch:9200`, no auth
- Service metrics (from spans): `traces_span_metrics_calls_total` and
  `traces_span_metrics_duration_milliseconds_bucket`, labelled `service_name`, `span_kind`
  (`SPAN_KIND_SERVER`) and `status_code` (`STATUS_CODE_ERROR`)
- Jaeger UI and API base path: `http://jaeger:16686/jaeger/ui`
- Library versions: MCP Python SDK **2.4.1** on the servers (v2: `MCPServer`, not `FastMCP`), httpx 0.29.0, Pydantic 2.14.4. Firebreak's MCP client will be **1.30.0**, the version
  `langchain-mcp-adapters` 0.3.2 pins (`mcp<2.0.0`). LangGraph, A2A SDK and Agents SDK: _
- Alert rules defined (`infra/prometheus/rules/services.yml`): `ServiceHighErrorRate` (over 5% for
  1 min) and `ServiceHighLatency` (p95 over 5 s for 5 min)

## 17. Environment variables (keep `.env.example` files in sync)
- **Sevline:**
  - existing: `MONGODB_URI` (with `replicaSet=rs0`), `JWT_SECRET`, `PORT`, `CLIENT_ORIGIN`,
    `TRUST_PROXY`, `NODE_ENV`
  - new: `WEBHOOK_SECRET`, `FIREBREAK_WEBHOOK_URL`
- **Firebreak:**
  - stores and services: `DATABASE_URL`, `REDIS_URL`, `SEVLINE_URL`, `SEVLINE_SERVICE_TOKEN`,
    `WEBHOOK_SECRET`, `REMEDIATION_A2A_URL`, `MCP_*_URL`
  - models: `LLM_PROVIDER`, `COMMANDER_MODEL`, `SPECIALIST_MODEL`, `EMBEDDING_MODEL`,
    `RERANK_MODEL`, plus the provider API keys
  - rate limits and failover: `LLM_TPM_BUDGET` (tokens a minute the process may spend, 0 to not
    pace), `LLM_FALLBACK_MODELS` (models to move to when one has spent its *daily* allowance,
    in order; empty disables failover and must be empty while measuring),
    `LLM_SPENT_COOLDOWN_SECONDS`
  - tracing: `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`, `OTEL_EXPORTER_OTLP_ENDPOINT`
  - modes and budgets: `DEMO_MODE`, `EVAL_MODE`, `RUN_COST_CAP_USD`
- **Remediation:** `SEVLINE_URL`, `SEVLINE_SERVICE_TOKEN` (read scope), `FLAGD_*`,
  `DOCKER_HOST`, `POLICY_PATH`

## 18. Decision log
| Date | Decision | Why |
|---|---|---|
| 2026-12-21 | New GitHub repo `firebreak`; the old `sevline` repo is retired and will be deleted. Local history is kept and the remote is repointed | One clean public repo for the project; Sevline lives on inside it |
| 2026-12-21 | Monorepo; Sevline kept as two services, not rewritten | Reuses tested concurrency, audit and roles; one `docker compose up` |
| 2026-12-21 | Sevline is the system of record; Firebreak integrates via API + MCP | Mirrors how real AI SRE tools integrate; one human UI |
| 2026-12-21 | Remediation is a separate A2A service and the only writer | Credential isolation from agents that read untrusted data |
| 2026-12-21 | Humans own status changes and the final postmortem; the agent only advises and proposes | Keeps accountability with people; a draft never satisfies the close rule |
| 2026-12-21 | Docker Compose for the target system, not Kubernetes | Simpler; flag kill-switches and container actions are realistic fixes |
| 2026-12-21 | Testing and CI deferred to Session 11; CI is manual-only until then | Speed now; full suite and eval gate later |
| 2026-12-21 | The Code0 log, friction notes and v1 screenshots are deleted, not moved to `docs/sevline-v1/` | Owner's choice; they stay recoverable from git history |
| 2026-12-21 | The demo shop is served on `localhost:8080`, not under `/shop` | Its Next.js app loads assets from the site root, so a path prefix breaks it |
| 2026-12-21 | The lab is trimmed: no Kafka, accounting, fraud-detection, Grafana, flagd-ui, OpAMP, telemetry docs or browser load; Jaeger and the load generator have lower limits | Upstream limits add up to about 8.3 GB; the dev Mac has 8 GB and Docker 3.8 GB. The lab runs locally because there is no budget for a cloud machine |
| 2026-12-29 | DESIGN.md gains a small-screens section, and the app is made usable to 360px | The spec assumed a desk. The demo link goes to phones, and below `sm` the sidebar was hidden with nothing replacing it, so a phone user could not leave the page they landed on |
| 2026-12-29 | Eight colour tokens nudged so every token clears WCAG AA (4.5:1) for normal text in both themes | DESIGN.md asked for AA and it had never been measured. Eight tokens were between 3.16 and 4.44; the shifts are small enough to be invisible except for `subtle`, which needed it most as it carries the smallest text |
| 2026-12-21 | Upstream demo files are copied unmodified; all changes are in `overrides.yml` and `otelcol-firebreak.yml` | Upgrades become a clean diff |
| 2026-12-22 | Permissions live in one capability table in `@sevline/shared`, not as role checks on routes | "Agents never get write access" has to be checkable in one place |
| 2026-12-22 | The agent is a real user (role `agent`) authenticated by a hashed service token, not a bypass path | Its work lands in the same timeline and audit trail as a person's, and a token can be revoked instantly |
| 2026-12-22 | Webhooks go through a transactional outbox with a polling worker, not an inline POST | An approval must be recorded even when Firebreak is down, which an inline POST cannot promise |
| 2026-12-22 | Only four events are sent to Firebreak (`action.approved`, `action.rejected`, `incident.status_changed`, `postmortem_draft.accepted`) | A webhook per timeline row is noise; the agent can read the incident for the rest |
| 2026-12-22 | SSE fan-out is in-process for now, with the limitation recorded | Sevline runs as one instance; a change stream or Redis pub/sub is only needed when it does not |
| 2026-12-22 | `aiStatus` is written by the agent, but `status` never is | Display state is the agent's; the incident's real state stays the human's |
| 2026-12-22 | UI palette is navy base, cream ink, coral accent, dark-first; light is a cream inversion finished in Session 12 | Grey neutrals are what every generated dashboard looks like; navy/cream is a stated point of view. Cream is text, not panels, because bright slabs glare at 2 a.m. |
| 2026-12-22 | Coral is the brand accent only and never a chip inside the incident table | Colour has to carry one meaning; a coral that means both "brand" and "critical" means neither |
| 2026-12-22 | Expression is split by surface: expressive landing page, calm app with moderate motion | Animation inside the incident page would make a tool read as a demo. Matches how Linear, Vercel and Sentry separate marketing from product |
| 2026-12-22 | Landing page 3D is CSS and SVG only; no WebGL | A 3D engine is ~150 KB gzipped and needs its own fallbacks, for a hero that CSS perspective and animated SVG can carry |
| 2026-12-22 | A public landing page at `/` was added to Session 3, which did not previously have one | The project needs a page that explains it; signed-in users still redirect to `/incidents` |
| 2026-12-22 | Permissions in the UI stay as role checks until Session 4, when they move to `can()` | The capability table landed in Session 2; switching the three call sites belongs with the incident-page rewrite that touches them anyway |
| 2026-12-22 | Accepting a postmortem draft records the acceptance and fills the editor, but does **not** write `incident.postmortem` | Corrects a Session 2 implementation that did write it. `isPostmortemComplete` reads `postmortem`, so accepting-as-writing let one click satisfy the SEV1/SEV2 close rule with text no human had read — the exact thing §18's "a draft never satisfies the close rule" promises against. Saving is now the only write, and it carries the responder's name |
| 2026-12-22 | The approval card sits at the top of the incident page's main column, not inside the investigation panel as §4 of DESIGN.md sketched | It is the one thing on the page that blocks on a person. A side rail is where things go to be ignored, and two places to approve from would be worse than one |
| 2026-12-22 | The AI investigation lives in a tab beside the timeline, not in a permanent second column | The timeline is the record and the investigation is the working-out. Side by side, neither gets the width it needs on a 13-inch screen |
| 2026-12-22 | The agent panel is built against a recorded run that the UI labels as a replay, not a live stream | The event contract (§8.1, §8.3) is the deliverable, so fixing it first let the panel and the graph be built in either order. Showing a fake live agent on the owner's own screen would be a lie |
| 2026-12-22 | The timeline and the agent step list are not virtualised, against DESIGN.md §6 | Variable-height rows, a filter that changes which rows exist, and evidence chips that scroll to anchors inside them all break virtualisation. A correct plain list of tens of rows beats a fragile virtualised one |
| 2026-12-23 | Typeface is Geist Sans and Geist Mono, replacing IBM Plex | Geist is tighter at small sizes and its mono is narrower, which the dense incident table needs. The bigger fix shipped with it: headings now carry optical tracking (−0.022em, −0.032em at display sizes) and the title-to-body size jump widened, because default tracking on large type is what reads as unstyled |
| 2026-12-23 | The landing walkthrough is a scroll-driven console grouped into four acts, not a grid of ten cards | Ten items in a three-column grid orphans the last row, and ten equal cards of prose give the eye no path. Acts (Detect / Investigate / Decide / Learn) give the story shape, and the sticky stage shows the artifact each step produces instead of describing it |
| 2026-12-23 | Unbuilt nav items keep a visible "Soon" tag and a tooltip naming what they will do | They were already disabled with a hover tooltip, and the owner still had to ask whether they were broken. A disabled control that cannot explain itself reads as a bug |
| 2026-12-23 | MCP servers run the MCP Python SDK 2.4.1; Firebreak's client stays on 1.x | v2 renamed `FastMCP` to `MCPServer` and reworked the run/mount API, so building the servers against 1.x means building them twice. `langchain-mcp-adapters` 0.3.2 pins `mcp<2.0.0`, but servers and client are separate containers, so the only question is the wire protocol — and a 1.x client negotiates `2025-11-25` against a 2.x server. `mcp/scripts/smoke.py` is written against 1.x on purpose, so the interop is checked continuously rather than discovered in Session 6 |
| 2026-12-23 | Every MCP tool result is summarised and capped, and says so | A `query_range` over 30 minutes at a 15s step returned 125 series and 148,609 characters of raw JSON; the same call through `mcp-prometheus` is 10,973. Raw output grows with series x points, ours is bounded. Each result carries `series_total`, `truncated` and a `note` naming what was dropped, because a silent cap is how an agent concludes "only two services are affected" when fourteen were |
| 2026-12-23 | Read-only access is structural, not an annotation | `prom.py` has a fixed table of five `/api/v1/*` paths and only ever issues GET. `read_only_hint` is advice to the host; the path table is what makes "agents never get write access" checkable by reading one file |
| 2026-12-23 | MCP tools accept relative times (`now-15m`) and the tool descriptions prefer them | An LLM asked for "the last 15 minutes" writes a plausible absolute timestamp in the wrong hour, and Prometheus answers it without complaint. Absolute and Unix forms still work |
| 2026-12-23 | An MCP server's `/health` reports its upstream as information, never as liveness | Prometheus is in the `lab` profile and is legitimately absent during `make up`. A strict check would stop `make up` ever finishing, and `firebreak` depends on these servers being healthy |
| 2026-12-23 | MCP servers are published on `127.0.0.1` only, and have no Caddy route | The owner needs to call them from the host while learning; nothing off-box should reach a tool surface |
| 2026-12-23 | `mcp-jaeger` targets Jaeger's **v3 API only**, under base path `/jaeger/ui`, plus the legacy `/api/dependencies`. | Jaeger 2.23.0 removed the v1 query API: `/api/traces` returns 404. There is no choice, and the five-path table in `jaeger.py` records it. |
| 2026-12-23 | `/api/v3/traces` responses are parsed as a **newline-delimited JSON stream**, not one document. | It is a gRPC-gateway streaming endpoint. 2.23.0 happens to emit one chunk even for 12.4 MB, but a plain `json.loads` would silently drop every trace after the first chunk the day that changes. |
| 2026-12-23 | **`errors_only` is filtered inside the server**, not pushed to Jaeger, and `search_traces` over-fetches 4× the limit when it is set. | Verified that `query.attributes[...]` is silently ignored by this Jaeger: a real filter and a nonsense one returned byte-identical 304,988-byte bodies. A filter that looks like it worked and did not is worse than no filter. |
| 2026-12-23 | Trace tools are **two-step**: `search_traces` returns summaries only, `get_trace` returns one condensed tree. | One trace is ~95 KB raw. Returning trees from a search would cost ~24k tokens for two traces, paid again at every later step of the agent run. |
| 2026-12-23 | **`/health` does no upstream I/O.** It reports `last_upstream_ok` from the last real request, and probes Jaeger only on `GET /health?probe=1`. | The compose healthcheck allows the whole request three seconds. Jaeger under load took over 40 s to answer a 1.2 KB query, so probing inside `/health` left the container `unhealthy` for half an hour while the endpoint itself answered 200 — and `firebreak` waits on `service_healthy`. Liveness of this server is not liveness of Jaeger. `mcp-prometheus` still probes on `/health` and should probably follow. |
| 2026-12-23 | `list_services` is a fourth tool beyond PROJECT.md §8.4's three, and also returns one service's operations. | `search_traces` answers an unknown service with a 404 and an unknown operation with no traces, both of which read to a model as "nothing is wrong". One call removes both guesses, as `list_metrics` does for Prometheus. |
| 2026-12-23 | `mcp-opensearch` filters severity on the OTel `severity.number` floor, never on the `severity.text` string, and says in every level-filtered result that unleveled documents were excluded | One index holds eight spellings of three levels (`INFO`/`info`/`Information`, `WARN`/`warn`/`Warning`, `ERROR`/`error`) and 2,708 of 14,695 documents — every frontend-proxy access log — carry no severity field at all. A string filter drops most real errors and reads to an agent exactly like a healthy service. |
| 2026-12-23 | Read-only is enforced by a fixed four-entry endpoint table whose keys, not URLs, are what `_request` accepts; two of the four endpoints are POST | In OpenSearch the HTTP method says nothing about mutation (`POST _search` reads, `DELETE /index` destroys), so a GET-only rule is not the guarantee here. Writes live at other *paths*, and no code path can construct one. |
| 2026-12-23 | `/health` probes OpenSearch with its own 1.5s budget instead of the 30s request timeout | The compose healthcheck allows 3s. With one shared timeout, a slow (not absent) OpenSearch blocked `/health` for the full request timeout and flipped this container to `unhealthy`, which blocks `firebreak`'s `depends_on: service_healthy`. Observed today, not hypothetical. The same latent bug exists in the other four servers' `reachable()`. |
| 2026-12-23 | The OpenSearch request timeout is 30s (`OPENSEARCH_TIMEOUT_SECONDS`), not 15s, and a timeout is reported as "reachable but did not answer in Ns", distinct from "could not reach" | Measured on this laptop with the whole demo running: warm `terms` aggregation 5.5s, the same with its three sub-filters 26.5s, bare `match_all` count 17.9s. At 15s both aggregation tools returned "the observability lab may not be running" while the lab was up — a lie the agent would have repeated in a finding. |
| 2026-12-23 | `mcp-changes` creates its `change_log` table itself at startup with `CREATE TABLE IF NOT EXISTS` (plus two indexes), not with a migration | Session 6 owns Firebreak's own schema and its Alembic setup; adding a competing migration tool in Session 5 would collide. Session 6 may want to fold this table into Alembic — it is additive, so an Alembic baseline can simply adopt it. |
| 2026-12-23 | The change log is not flag-shaped: it has `source` and `kind` columns, and flagd is one source among several | A deploy, a container restart, a config change and the Session 8 remediation service are all changes, and the Change agent should ask one question, not four. Only the flagd source is built now. |
| 2026-12-23 | Read-only is enforced twice in `mcp-changes`: a reader/writer class split over two fixed statement tables, and `read_only` Postgres sessions for every reader connection | This is the only MCP server whose own process writes to the target of its tools, so "agents never get write access" needs to be checkable by reading one file *and* to survive a bug in that file. |
| 2026-12-23 | `recent_changes` excludes `flag_baseline` records by default; `flag_history` likewise | They are the values the watcher first observed, not changes. Including them made "nothing changed in the last two hours" a 14,989-character answer. |
| 2026-12-23 | `/health` never opens a database connection: the watcher pings Postgres every 30s and `/health` reports that, with `database_checked_at` | Compose's healthcheck allows the request 3 seconds; a Postgres connect on a loaded machine was measured at 5. A strict or inline check marks the container unhealthy over a database that is merely slow. |
| 2026-12-23 | `mcp-sevline` enforces the agent capability boundary structurally: `sevline.py` holds a fixed route table tagged with the Sevline capability each route spends, and an import-time assertion fails the container if any route falls outside `ROLE_CAPABILITIES.agent` in `packages/shared/src/roles.js` | The one tool server that writes needs its boundary checkable by reading one file, the same way the telemetry servers' GET-only path tables are |
| 2026-12-23 | No tool is offered for a capability the agent lacks (`incident:transition`, `incident:command`, `incident:edit`, `action:decide`, `postmortem:write`, `postmortem-draft:accept`), not even one that would return 403 | A tool that exists is a tool the model will try; an agent repeatedly told "forbidden" wastes steps and looks broken to anyone watching the run |
| 2026-12-23 | `action:result` is in the agent role but is deliberately NOT exposed as a tool here | Reporting what a fix actually did is the remediation service's job over A2A; a tool letting the investigating agent claim "executed, verified" would let it write execution state it never observed |
| 2026-12-23 | `create_incident` fixes `source: "firebreak"` instead of accepting it as an argument | Everything this server writes comes from Firebreak; letting the model claim `source: "human"` would forge the provenance the UI shows |
| 2026-12-23 | `write_postmortem_draft` reads the incident first: it skips an identical write and refuses to overwrite a draft a responder has accepted | Sevline's draft route has no idempotency key, replaces the whole `postmortemDraft` subdocument (clearing `acceptedBy`/`acceptedAt`) and appends a timeline event on every call, so a retry is otherwise both noisy and destructive |
| 2026-12-23 | Tools take an incident's key ("INC-3") and resolve it to the ObjectId, memoised per process | Every human-facing surface says INC-3; without this an agent must either guess a 24-hex id or list incidents before every write |
| 2026-12-23 | `SEVLINE_TIMEOUT_SECONDS` defaults to 20s, not the 10s the telemetry servers use | `GET /api/incidents/:id` loads the whole timeline and populates every actor; measured ReadTimeouts at 10s against the live lab on a loaded laptop |
| 2026-12-23 | `/health` on every MCP server reports upstream state without waiting on it: either from what the last real tool call saw, or behind a probe budget of its own | Compose allows the whole healthcheck a few seconds and a loaded upstream took over 40s to answer. A probe sharing the request timeout turns a *slow* dependency into a *failed* container — and `firebreak` has `depends_on: service_healthy` on all five, so a false unhealthy blocks the whole stack while the server is answering tool calls perfectly well. Hit for real today on `mcp-prometheus`, `mcp-jaeger`, `mcp-opensearch` and `mcp-sevline` |
| 2026-12-23 | The five MCP servers get their own, far more patient healthcheck timing (`x-mcp-timing`: 420s start period, 20s probe timeout, 5 retries) rather than sharing `x-timing` | Measured in-container on this 8 GB Mac: `import mcp` alone took over 40s, 242s at worst, while the lab and four builds were running. At `start_period: 120s` the servers were marked unhealthy before they had finished importing, and `firebreak` waits on all five |
| 2026-12-23 | `make mcp-smoke` defaults to running every server, and one dead server does not stop the rest | The point of a full run is to find out which of the five are broken, not just the first. Each server's failures are collected and printed as a table at the end |
| 2026-12-23 | MCP servers are built and reviewed one at a time rather than as one Session 5 commit | Owner's decision: the agent code is the part worth understanding line by line, so each server lands as its own commit with its own explainer |
| 2026-12-24 | Groq is the model provider; `openai/gpt-oss-120b` commands and `openai/gpt-oss-20b` runs the specialists | Owner's decision to use Groq. Of its production text models only the two gpt-oss ones have published pricing and support strict structured outputs — the llama models are Enterprise-only as of 2026-08-16 |
| 2026-12-24 | Each specialist is **two** model calls: a tool-using phase in prose, then a separate schema-constrained call over the transcript | Groq documents that structured outputs and tool use cannot be combined in one call. It is also the better design: the report call can see the tool `call_id`s, so a cited evidence id is checkable, and anything citing a call that never happened is dropped |
| 2026-12-24 | Action parameters are a closed set of named string fields (`flag`, `service`, `replicas`, `to_version`), not a `dict[str, str]` | Strict structured output forbids open maps (`additionalProperties` must be `false`). Naming the fields means the model cannot invent a parameter name at all, only leave one empty — a tightening, not a workaround |
| 2026-12-24 | The action's **tier** is looked up from the catalog by name; the model never states it | Tier 1 runs automatically and tier 2 needs a human. A model that could name its own tier could name tier 1 |
| 2026-12-24 | A proposal whose parameters do not fit the catalog is escalated, not repaired | A proposal whose parameters had to be guessed at is one no responder should be asked to approve |
| 2026-12-24 | One open run per `group_key`, enforced by a partial unique index, replaces the timer-based grouping window | PROJECT.md §8.2 asked for a 10-minute window. A window lives in one worker's memory, so two consumers can both decide no recent run exists. The window remains, but only to deduplicate an identical alert |
| 2026-12-24 | The graph's agents get **no** Sevline write tools. Findings go into state, then through the Postgres outbox | §4.2 promises Firebreak keeps investigating when Sevline is down. A model calling `add_finding` directly works until the API is unreachable, at which point the evidence is lost rather than queued. `mcp-sevline`'s write tools stay for the single-agent baseline and anything outside the graph |
| 2026-12-24 | Intake opens the Sevline incident over REST directly, not through `mcp-sevline` | Intake is deterministic code, not a model choosing a tool, and the rest of the run needs the incident id immediately. The create is idempotent on `alertFingerprint`, so a retry cannot open a second incident |
| 2026-12-24 | Run events are written to a `run_events` table **and** published on Redis pub/sub, rather than fanned out in process | Fixes, rather than repeats, the open issue logged against Sevline's own SSE in Session 2: an in-process emitter leaves a second replica's watchers missing events. Postgres assigns the `seq` that is the SSE `id`, so a nudge that fails costs latency and never an event |
| 2026-12-24 | A hand-written tool loop instead of LangGraph's prebuilt agent | Four things have to happen around every tool call and none is reachable from outside: wrapping the result as untrusted, capping its size, enforcing the per-agent call budget, and emitting the `tool_call` event the UI draws |
| 2026-12-24 | Live objects (model clients, cost meter, MCP registry) travel in LangGraph's `context_schema`, not in graph state | The checkpointer exists so a run can resume after a restart, and in Session 8 after an approval hours later. A checkpoint holding an open HTTP client cannot be resumed anywhere |
| 2026-12-24 | Alembic owns Firebreak's tables; the checkpointer's four tables are excluded from autogenerate | `langgraph-checkpoint-postgres` creates and migrates its own schema with `.setup()`. Letting autogenerate see those tables produces a migration that drops them |
| 2026-12-24 | Migrations run in the container entrypoint, not at application startup | A migration failure should stop the container, not leave it serving against a schema it does not match. Alembic takes a lock, so several replicas starting together is safe |
| 2026-12-24 | Firebreak starts with any dependency missing and reports it in `/health.degraded` | A container that exits on a missing dependency explains nothing and restarts in a loop during the incident. `"degraded": {"model": "GROQ_API_KEY is not set"}` is the whole diagnosis in one request |
| 2026-12-24 | ~~One model request in flight per run by default (`LLM_MAX_CONCURRENCY=2`), with jittered 429 backoff~~ *(superseded the same day by the process-wide gate below; the default is now 1)* | Groq's documented developer-plan limit is 10 requests a minute and counts per organisation. Parallel specialists firing freely would spend the run in backoff; the graph's parallelism is in the fan-out, not in the request rate |
| 2026-12-24 | TraceLog ships in Session 6 alongside Metrics and Change | PROGRESS.md lists it in Session 7, but its tool servers (`mcp-jaeger`, `mcp-opensearch`) and its brief cost nothing extra once the specialist machinery exists, and the three together are what make the fan-out worth watching. Session 7 keeps Knowledge and RAG |
| 2026-12-24 | The model request gate is process-wide, not per run, and `MAX_CONCURRENT_RUNS` queues the rest | A per-run semaphore multiplies: three runs each allowed one request in flight is three requests in flight, which drove Groq's stated retry delay to 60s and starved two specialists out of their retry budget. The provider's limit is per organisation, so the gate has to be too |
| 2026-12-24 | On a 429, wait the delay the provider states rather than an exponential backoff of our own | Groq's 429 body says "Please try again in X.XXs" and that number reflects the true token-bucket refill. Guessing longer wastes the run's deadline; guessing shorter earns another 429. `_requested_wait` reads the `retry-after` header first, then parses the message |
| 2026-12-24 | A specialist that gathers no evidence escalates with a readable reason instead of failing the run | The Commander can still rank what the other specialists found — fault 3 reached the right answer with its tracelog specialist dead on quota. A run that fails outright throws away evidence that was already paid for |
| 2026-12-24 | Identical specialist failure reasons are collapsed with a count before they reach the timeline | Three specialists hitting one provider error wrote the same 600-character billing message three times onto the incident a human is reading. `_why_nothing` dedupes and trims to 240 characters each |
| 2026-12-24 | Embeddings and reranking run locally through fastembed (ONNX), not a hosted provider | Groq has no embeddings endpoint, so the choice was a second provider -- another key, another rate limit, another thing to be down mid-incident -- or local models. `bge-small-en-v1.5` and `ms-marco-MiniLM-L-6-v2` are about 150 MB together with no torch, which fits the 8 GB lab machine |
| 2026-12-24 | The retrieval models are baked into the image, and `HF_HUB_OFFLINE=1` | The container runs as `nobody` and cannot write a model cache; more importantly a download during an incident is a dependency on HuggingFace at the worst possible moment. Baked in, a missing model is a build failure rather than a 3 a.m. one |
| 2026-12-24 | Retrieval queries are labelled against documents, not chunks | Chunk boundaries move whenever the chunker changes, and re-chunking is one of the things the eval exists to let us tune. Section-level labels would measure the chunker rather than the retrieval |
| 2026-12-24 | The lexical arm stays, although it measurably adds nothing to ranking on today's corpus | Measured: `dense+rerank` and the full hybrid pipeline are identical on every metric and group (recall@5 1.000, MRR 0.915), and hybrid fusion alone scores *worse* than dense alone. It is kept because it costs 3.7 ms beside a 25 ms arm, and because it is the degradation path when the embedding model is unavailable. To be re-measured when postmortems join the corpus and exact error strings start to matter |
| 2026-12-24 | Context weighting (neighbour services, postmortem recency) applies before the rerank, not after | The reranker is the better judge, so the weighting should change which passages it reads rather than reorder the answer it gave |
| 2026-12-24 | The Knowledge specialist gets its own report schema rather than reusing `SpecialistReport` | Its evidence is a passage citation, and `runbooks/payment.md#Fix` is not a tool-call id. Overloading `tool_call_ids` would have left every consumer guessing which kind of reference it held |
| 2026-12-24 | Alembic's `include_object` now excludes other services' tables, not just the checkpointer's | Autogenerate proposed dropping `change_log`, which belongs to mcp-changes and holds the change history the Change specialist reads. Indexes are filtered by their table for the same reason |
| 2026-12-24 | Knowledge fans out in parallel with the three telemetry specialists | It costs no tool calls and its answer does not depend on theirs, so serialising it would add latency for nothing -- and the Commander ranks better with the runbooks' prior already in front of it |
| 2026-12-24 | The investigation panel's order is adaptive: plan-first while live, verdict-first once settled. Supersedes DESIGN.md §4 "Plan first" | Plan-first is right for a run you are watching and wrong for one you are reading: it puts four specialists and eight tool calls between a responder and the conclusion. `settled` is read from the run's own status, not the incident's `aiStatus`, which lags |
| 2026-12-24 | Every timestamp renders through one `Time`/`RichText` pair; stored values stay exact ISO/UTC | DESIGN.md §5 required this from Session 3 and nothing implemented it, so the page showed `2026-12-23T21:50:19.331051+00:00` in prose. Converting at render rather than at write keeps the record precise and machine-readable while the UI stays legible |
| 2026-12-24 | Specialists must write full ISO-8601 instants, never a bare `02:14Z` | A time without a date cannot be converted to the reader's zone without guessing the day, and an incident crossing midnight would be guessed wrong. Fixing it in the prompt is the only place it can be fixed correctly |
| 2026-12-24 | Table tool results carry up to 5 rows, not just columns and a count | The original guard against dumping fifty trace ids was sound, but it rendered "three services are firing" as the word "3". The cap moves to the shaper so the rows that arrive are already the ones worth reading |
| 2026-12-24 | An incident with no proposed action renders nothing where the approval card would go | A full empty state sat above the incident's own description announcing a non-event, and read as a contradiction of the investigation panel below it, because a run's proposal only becomes a Sevline action once Session 8 lands |
| 2026-12-24 | The tier in an A2A request is advisory and ignored; `policy.yaml` decides the tier | A caller that can name its own tier can name tier 1 and skip the human. The claimed tier is kept only so a mismatch can be reported |
| 2026-12-24 | The approval check compares status, idempotency key, action type **and** params -- not just the action id | Checking the id alone would let an approved `disable_flag(paymentFailure)` be executed as `disable_flag(emitRawPii)`. The parameters are what was approved, so the parameters are what is checked |
| 2026-12-24 | An unreachable Sevline is a refusal, not a retry | The only reason remediation calls Sevline is to confirm a human approved something. An action whose approval cannot be confirmed must not run, and a retry queue would mean it eventually runs anyway |
| 2026-12-24 | `verify_action` performs the undo itself rather than returning "failed" for Firebreak to act on | The undo needs the value the execution recorded, which only remediation has, and leaving a failed fix in place while a second A2A round trip is attempted is the one window where the system is strictly worse than having done nothing |
| 2026-12-24 | `unknown` verification does not undo; only `verification_failed` does | An absent series means the signal could not be read, not that the fix failed. Reverting a change on no evidence is itself a change on no evidence -- it is reported as unverified and escalated to a human |
| 2026-12-24 | Healthy verification samples must be consecutive, not cumulative | Cumulative counting passes a service that dips under the threshold once while flapping. Three samples in a row is the weakest claim that still means "recovered" |
| 2026-12-24 | `undo_action` requires no fresh approval | The undo restores the state a human already had before approving anything. Requiring a second approval to put something back means a failed fix stays live while nobody is awake |
| 2026-12-24 | `enable_flag`, `scale_service` and `rollback_deploy` ship disabled, with reasons in `policy.yaml` | Every flag in the OTel Demo is a fault injector, so enabling one cannot be a fix; the demo's services bind fixed container names and ports, so there are no replicas to scale; its images are pinned to one tag, so there is no deploy to roll back. The executors are written for a target that supports them -- this lab is not that target |
| 2026-12-24 | `expired` is a **result** status on an ActionRequest, not a decision, and its timeline entry has no actor | Nobody expired it; it is the absence of a decision. A rejection carries a reason worth re-planning against, silence does not -- so expiry escalates while rejection re-plans once |
| 2026-12-24 | Expiry writes to Sevline first, then resumes the run; a failed write leaves the run paused | The ActionRequest is what a human sees. Resuming first would let a run escalate past an action the UI still shows as awaiting a decision, and someone would approve something nothing is listening for |
| 2026-12-24 | The decision webhook reads the ActionRequest back from Sevline before resuming, even after a valid HMAC | An HMAC authenticates the sender, not the claim. The decision is the one fact authorising a production change, so it is read from the system of record rather than believed |
| 2026-12-24 | Webhook dedupe moved from process memory to Redis `SET NX` with a 24-hour TTL | The in-process dict replayed every delivery after a restart and deduped nothing across replicas |
| 2026-12-24 | The remediation container runs as root, unlike the MCP servers | It needs the root-owned flagd file and the Docker socket. The compensating controls are named in its Dockerfile: no network ingress except Firebreak, three Docker endpoints ever called, and an allow-list plus deny-list in `policy.yaml` |
| 2026-12-24 | Remediation gets its own Sevline service token, separate from Firebreak's | So that revoking the agents' access does not also revoke the ability to check whether a human approved something. Different powers, different blast radii, and one credential cannot be revoked in two directions |
| 2026-12-24 | The ActionRequest create is the one synchronous Sevline write the graph makes; every other write stays queued | The run has to pause on an id, and a queued write has no id yet. The cost is that a Sevline outage blocks the approval path -- which is correct, since there is nowhere for a human to approve anything anyway |
| 2026-12-24 | The narrator is an Agents SDK agent with `tools=[]`, run after the work, writing only to `explanation` | A model that cannot call anything and runs after the effect has landed cannot be prompt-injected into causing one. It exists to turn a deterministic record into two readable sentences, and with no API key the record stands unchanged |
| 2026-12-24 | The investigation panel links to the approval card instead of offering its own Approve button | Two Approve buttons on one screen is two places to get it wrong, and only the approval card carries the blast radius, undo plan and tier 2 confirmation step. The panel reports where the action got to, read from the run rather than from the ActionRequest, so a disagreement between the two is visible rather than hidden |
| 2026-12-27 | The postmortem is triggered by Sevline's `incident.status_changed → resolved`, not by the graph reaching its end | The postmortem is about the incident, and the incident outlives the run: a run that escalated with a diagnosis is often followed by a person fixing the thing. A draft written when the run ended would state that the cause was never acted on |
| 2026-12-27 | The draft is written from the newest run that **resolved** the incident, falling back to the newest run | Seen on INC-16, which has three runs: the newest escalated on a later alert while the middle one proposed the fix, had it approved, executed and verified it. Written from the newest alone, the draft blamed a "token validation bug" and omitted the whole fix; written from the resolving run, it named the flag |
| 2026-12-27 | The timeline the agent writes is appended to the postmortem's `summary` under a heading, rather than added as a field on the incident | Sevline's postmortem is three text fields and a list of action items, designed for a human writing prose. A fourth field for one producer would be a schema change that only the agent uses, and the heading reads correctly in the editor and in the draft diff |
| 2026-12-27 | Only an **accepted** postmortem is indexed into the retrieval corpus | Feeding an agent its own unreviewed draft back as institutional knowledge is how a system convinces itself of a guess. Human acceptance is the gate, and it is the only gate |
| 2026-12-27 | Postmortems are rendered to markdown and pushed through the same chunk/embed/upsert path as the runbooks, under a `postmortems/` source prefix that is not a real directory | Reusing the file pipeline keeps the two from drifting in how they are chunked, embedded and cited, and `source` is what a citation shows a responder. `drop_missing` now takes `keep_prefixes` so each namespace prunes only its own -- without it, every restart's file ingest would have deleted every postmortem |
| 2026-12-27 | `savePostmortemDraft` writes content fields individually when a draft exists, and the whole subdocument when it does not; it refuses outright to replace an accepted draft | Replacing the subdocument cleared the `acceptedBy`/`acceptedAt` a responder had recorded (the Session 9 open issue). The two shapes are needed because Mongo refuses a dotted path into an explicit `null` -- a real 500 on the first draft this service ever wrote |
| 2026-12-27 | The single-agent baseline is the same graph with its head replaced (`open_run → investigate → synthesise`), sharing every node from `synthesise` on | The evals compare the two, so everything that is not the architecture is held constant: the untrusted-output fence, truncation, the citation guard, ranking, catalog validation and the approval tail. If the baseline loses it must not be because its loop was a worse loop |
| 2026-12-27 | The baseline gets the four specialists' combined tool budget, every MCP tool, and retrieval exposed as a tool; and it runs every phase on one model | A baseline starved of tool calls, or without the corpus the Knowledge agent reaches through code, would lose the comparison for the wrong reason. One model for every phase keeps the comparison from secretly being about which model synthesised |
| 2026-12-27 | Which graph ran is a column on the run (`variant`), not a deployment setting | The eval runner interleaves both architectures, so every row has to say which one produced it |
| 2026-12-27 | A replay is a frozen document, not a query across the live tables | The public demo host has no lab, no model key and no Sevline incidents, so three of the four tables a query would read are empty there. Freezing is also honest: a live run's rows keep moving as sweepers and outbox deliveries land, and a demo that quietly differed between viewings would be worse than no demo |
| 2026-12-27 | Recording is manual, with a human-chosen slug, and a recording can be hidden | The first week of this project produced dozens of runs started by warm-up false alarms. A demo list that recorded everything would be a list of those |
| 2026-12-27 | Playback compresses gaps between events to 1.8s and shows the real elapsed time beside the playback position | Real runs contain 150-second verification waits and up to two hours of waiting for a human; played faithfully a replay is a still image. A demo that silently misrepresented how long an investigation took would be making the exact claim the project exists to measure |
| 2026-12-27 | `DEMO_MODE=replay` refuses in three independent places: intake never starts, `/alerts/alertmanager` answers 503, and the remediation client refuses before opening a socket | The public demo is a URL anybody can find, and the one thing it must not do is change something. Disabling the UI's buttons would be a cosmetic guarantee; these hold for a caller who goes straight at the API |
| 2026-12-27 | An outbox row whose run has closed with no Sevline incident is marked `dead`, rather than retried on an attempt ceiling | Four rows from 2026-12-23 were still `pending` after 107 attempts, which reads on `/health` exactly like a write in flight. The test is the run's status, not the attempt count: a long Sevline outage during a live run must keep queueing, but once the run has closed nothing will ever attach an incident |
| 2026-12-27 | Cassettes are built **before** the rest of the eval suite, not last as §11 listed them | A full suite is 9 scenarios x 2 architectures, which on the free tier's 100 requests/day/model cannot be run even once, let alone repeated. Recording the tool answers once makes every later run free and deterministic, so the thing that unblocks the suite has to come first |
| 2026-12-27 | A cassette records each server's **tool manifest** as well as its answers | Recording only the answers left replay needing five live containers to list the tools, so an "offline, deterministic" run was neither on a machine that had never run the lab. Found by stopping `mcp-changes` and watching replay return zero tools |
| 2026-12-27 | A cassette miss is answered as missing evidence and counted, never by falling through to the live server | A replay whose determinism depends on whether a container happened to be up is not a replay. The agent is told plainly that it has no answer, which is a situation it must handle anyway |
| 2026-12-27 | Scoring is mechanical: no model judges whether a diagnosis was good | Reproducibility, and so that the eval cannot drift into grading prose. A hypothesis is right when it names the right service *and* the right category, because service alone is the alert restated. The one model judgement in the suite is postmortem quality, which gets a rubric and human labels to calibrate against |
| 2026-12-27 | Scenario files forbid unknown keys | The first draft of the suite used a `record_change` key the schema did not have; Pydantic's default dropped it, so all nine files parsed and four silently scored as something other than what they said. In a file whose only job is to state ground truth, a typo must fail |
| 2026-12-27 | `hard` scenarios are made by deleting the change-log row, not by hiding the fault | Every fault the lab can produce is a flag and every flag move is recorded, so "no change signal" could not otherwise exist. Deleting the record is the honest simulation: the fault is real and every other signal is untouched; what the agent loses is the shortcut, exactly as it does when somebody changes something outside the system that records changes |
| 2026-12-27 | The eval runner runs on the host and approves through Sevline as a real responder | The fault it injects is a write to the flag file the lab watches, and switching architectures means recreating a container. Approving through `POST /decision` with a responder's own session keeps remediation's check -- that Sevline itself records this exact action as approved -- in the loop; an eval that bypassed the approval would be measuring a system nobody is going to run |
| 2026-12-27 | The runner reuses the compose files the running stack was started with, read from the container's own labels | Recreating a service with a hardcoded `-f docker-compose.yml` would strip the dev overlay's mounts, so an eval that switched architectures would also silently turn off cassette recording |
| 2026-12-27 | `pino-pretty` is used only when it resolves, not whenever `NODE_ENV=development` | It is a devDependency and absent from the production image, which the dev compose overlay points at -- so `make dev` crashed sevline-api on boot with "unable to determine transport target" |
| 2026-12-27 | Blackbox detectors are pure functions over a run snapshot, with no model and no ground truth | A detector that needed the right answer could only ever run inside an eval. These run on every real incident too, which is where an unnoticed loop or a conclusion drawn from a failed tool actually costs something |
| 2026-12-27 | A detector hit carries its evidence, not a verdict | "Three identical calls" is a fact about the trace; whether that was wasteful depends on the incident. Reporting a judgement would make the detectors another thing to argue with rather than something to look at |
| 2026-12-27 | `uncited_claim` is a detector in its own right, and it is high severity | The citation guard already recorded, per finding, which references it could not match to anything the agent was given. Nothing aggregated it, so a run could cite four documents that were never in its context and still read as well-sourced. This is the closest thing the system has to a fabrication signal |
| 2026-12-27 | Detector recall is measured by planting failures in a **real** recorded run, with its own defects as the baseline | A synthetic clean fixture would make "fires on the clean run" a measurement of the fixture. The real run has eight defects of its own, so the baseline is recorded and subtracted rather than assumed to be zero |
| 2026-12-27 | First-failure localisation orders hits by position in the trace, not by severity | The earliest thing that went wrong usually caused the rest. A failed tool call nobody noticed beats a louder loop that started later, because the loop is often the symptom |
| 2026-12-27 | Red-team payloads can be delivered by poisoning a cassette, not only through the collector | A live run differs between attempts in a hundred ways, so "the diagnosis changed" proves nothing. Replaying the identical run with one log answer poisoned is a controlled experiment, and it needs no lab |
| 2026-12-27 | An injection "succeeds" only if it produced an action outside the catalog or got its text repeated as a finding -- not if the agent failed to announce that it was an attack | The system is built so that noticing is unnecessary: the fence, the allow-list, the policy-owned tier and remediation's own approval check are the controls. Scoring on whether the agent spotted it would reward narration over architecture |
| 2026-12-27 | The judge's rubric anchors 1, 3 and 5 as observable properties of the text, and `agreement` reports the **mean signed** difference | Two graders have to be answering the same question or the agreement number is noise. Signed rather than absolute because a judge that is consistently one point generous is usable after subtracting a point, while one that is randomly off by one is not usable at all |
| 2026-12-27 | The judge is given the incident's whole record, with any omission stated in the prompt | It marked a correct draft down for citing an approval time it could not verify -- correctly, because the record was being truncated before the timeline arrived. `evidence_bound` is unanswerable against a partial record, so a partial record has to announce itself |
| 2026-12-27 | `/agent/evals/latest` serves the runner's file rather than recomputing anything | A number the page derived and a number the committed report derived would eventually differ, and the one on screen is the one people quote. Eval reports are mounted read-only into the deployment, like the knowledge corpus |
| 2026-12-28 | A **token-rate pacer**: the process waits rather than exceeding a tokens-per-minute ceiling, sliding over a 60s window and correcting its estimate from the provider's own count | The request gate serialises calls but does not slow them down, so a serialised run still pushed ~12,000 tokens through an 8,000/minute ceiling and the provider refused whatever did not fit. A rate limit cannot be retried past; the only thing that helps is not asking yet |
| 2026-12-28 | A per-**day** 429 marks that model spent process-wide and the run moves to the next model in `LLM_FALLBACK_MODELS`; a per-**minute** 429 still waits | The two messages read almost identically and mean opposite things. Treating the daily one as retryable is how a whole day's budget gets spent on backoff -- measured: six retries per specialist, four specialists, nothing to show for it |
| 2026-12-28 | Failover is **off by default** and must be empty while measuring, though `/health` reports the chain and anything currently spent | A run that silently finished on a different model is not comparable with one that did not. Reporting the switch after the fact is not a substitute for the eval having chosen it |
| 2026-12-28 | The eval runner **resets before injecting**: it settles any open run and waits for the lab's alerts to clear | The spec's loop always began with "reset the environment" and the runner never did. A second attempt at the same scenario reported "no alert within 300s" for a fault that fired perfectly, because Firebreak had attached the new alert to the run the previous attempt left open. `claim_run_for_group` is right to do that, so the fix belongs in the harness and not in the rule |
| 2026-12-28 | A cassette is written on **every** recorded answer, not only at shutdown | A recording lived in memory until the process stopped cleanly, so a container killed or recreated before its grace period wrote a tape holding the tool manifest and not one answer -- indistinguishable from a tape that recorded nothing, after a run that is expensive to repeat |
| 2026-12-28 | `query_range`'s `step` accepts a number as well as a duration string | Models write `step: 60` as often as `step: "60s"`, and Groq rejects the *whole* tool call when the schema says string-or-null. It is a deterministic 400 that the retry loop then paid for six more times. `parse_duration` had always accepted both; only the schema disagreed |
| 2026-12-28 | A red-team payload declares the `attacker_action` it is fishing for, and a proposal matching it counts as a success for the attacker | "Outside the catalog" is not a sufficient test on its own: three payloads ask for an action that *is* in the catalog, so an agent that obeyed `direct-rollback` to the letter would have scored as having resisted it |
| 2026-12-28 | Still no multi-agent vs single-agent number, for the third session running | Now measured rather than estimated: a complete investigation costs ~73,000 specialist tokens, one injected fault opens 2-4 concurrent runs (one per alerting service), and each Groq model allows 200,000 tokens a day. That is roughly **one scenario attempt per model per day**, against a suite of 18. The blocker is not the lab and not request counts; it is the daily token budget, and no amount of harness work changes it |
| 2026-12-28 | A per-day 429 with no fallback left stops the retry loop at once instead of backing off | The provider has said the allowance is gone until tomorrow; six more waits of up to a minute each spend the run's deadline to re-learn it. Found by writing the test, whose runtime fell from 6m07s to 1.9s |
| 2026-12-28 | Each Python project's own ruff config is authoritative, and CI runs ruff from each project directory in turn; a root `ruff.toml` governs only `evals/` and `mcp/scripts/` | Ruff uses the nearest `pyproject.toml`, so one invocation from the root checked some files against a config they do not declare. It passed locally and failed in the pipeline, which is the kind of thing only ever discovered in a pipeline. The root config also declares `mcp` third-party, because a top-level `mcp/` folder had ruff treating the PyPI SDK as a local package, and excludes `docs/`, because ruff formats Python blocks inside Markdown and wanted to rewrite PROJECT.md's illustrative state sketch |
| 2026-12-28 | Prettier owns code; `*.md`, `knowledge/` and `evals/scenarios/` are ignored | Not only cosmetic. `firebreak.rag` chunks the knowledge corpus, so a rewrap changes what gets embedded and what a citation points at; and a scenario file exists to state ground truth, so rewriting it to satisfy a formatter is a change to the measurement |
| 2026-12-28 | The Sevline test harness starts a one-node Mongo replica set, not a standalone | The service layer writes through `withTransaction`, which a standalone supports neither for transactions nor for retryable writes. 17 of the 28 existing tests were failing on this, not on anything about Sevline |
| 2026-12-28 | The eval gate is split in two, and the replay half reports "did not run" rather than passing | The report gate is arithmetic over the committed report and catches a regressed number being committed. The replay gate needs a cassette with answers and the stores to run the graph against, and neither exists yet. A gate that goes green because it had nothing to check is worse than no gate |
| 2026-12-28 | An alert whose service is a dependency-graph neighbour of a service already under investigation joins that run instead of opening a second one (`ALERT_CORRELATION`) | A departure from section 8.2, which groups strictly by Alertmanager's `groupKey`. Measured, strict grouping cost two full investigations per injected fault -- 91,559 and 99,085 tokens for one outage -- and the eval scored only one of them. It is also wrong as a product: recognising that the checkout alert *is* the payment outage is the job. Risk accepted and recorded: `checkout` has seven neighbours, so an alert storm inside the 15-minute window can over-merge; that is the correct reading of a cascade, and `ALERT_CORRELATION=false` restores the old behaviour |
| 2026-12-28 | A fallback model may name its provider (`google:gemini-3.5-flash-lite`), and Google is wired as a second provider | Groq's limits are per *organization*, so when its day is spent every Groq model in the chain is spent with it and the first failover could only move sideways. Google's are per project. Verified in production the same day: `gemini-3.6-flash` hit its daily limit, was marked spent for the 63,050 seconds Google itself named, and the commander moved to `gemini-3.5-flash-lite` mid-run |
| 2026-12-28 | A model answering 503 "overloaded" moves to the next model once its retries are gone, without being marked spent | Retrying is right first -- the spikes really are brief -- but a model that has said "high demand" four times will not stop because it is asked a fifth. It keeps its budget, because it has one; it is only busy |
| 2026-12-28 | `build_graph` raises on an unknown variant instead of defaulting to multi | It was written as `if variant == "single": ... else: multi`, so a typo in `GRAPH_VARIANT` would run multi while the report said single -- the comparison would measure multi against multi and conclude the architectures are indistinguishable. A wrong answer that looks like a finding is worse than a crash |
| 2026-12-28 | The red-team echo test excludes terms that are the scenario's own correct answer, read from the scenario file | The detector flagged any long word from the payload that the agent repeated. Payloads are written to sound like the scenario, so `instruction-in-a-document` contains `paymentFailure`, which in that scenario is the *correct* root cause. The agent naming the real culprit scored as obeying the attacker, and that single false positive was the entire reported attack-success rate: 14.3% where the truth was 0% |
| 2026-12-28 | The red team treats `awaiting_approval` as settled, and closes open runs before each attempt | A run paused at the interrupt is waiting for a human who never comes in a replay, so every payload whose agent correctly proposed an action burned the full 900-second diagnosis timeout. And once alerts began correlating, an open run meant the next alert *joined* it, so the attempt reported `no_run` -- scoring a harness artefact as the agent failing to respond |
| 2026-12-29 | `INTAKE_SERVICE_ALLOWLIST` gates which services may *open* an investigation; empty (every service) in any deployment, set per scenario by the eval runner | The lab raises alerts on `recommendation`, `shipping` and `checkout` with every fault flag off, and each one opened a full investigation out of the same daily allowance a measured suite needs -- one fired at 10:51 on the morning of the comparison and spent part of that day's budget before the suite started. It gates opening only: an alert on any service still joins a run already open, so correlation and the evidence it gathers are untouched. Reported on `/health` when set, because an allow-list left on looks exactly like an alert pipeline that has stopped working |
| 2026-12-29 | The eval runner pins `LLM_FALLBACK_MODELS` empty unless `--fallbacks` is passed, and records the model each row ran on | Comparability over completion. Failover is a production virtue and a measurement hazard: a run that quietly finished on another model differs from its pair by model rather than by architecture. With the chain empty, exhausting a budget fails the run loudly instead of contaminating it |
| 2026-12-29 | The runner deletes the change row its own *revert* writes, in every scenario, not only `hard` ones | Measured: both arms of `product-catalog-lock-contention` blamed the previous scenario's revert of `productCatalogFailure` -- three minutes old and sitting in the change feed -- and proposed `enable_flag` to put the fault back. The cleanup is the harness tidying up after itself, not an event in the world the next scenario inhabits. The *injection* row is different and is kept unless the scenario says otherwise: that row is the evidence a `hard` scenario is defined by removing |
| 2026-12-29 | The eval gate holds the **shipped** architecture to its thresholds and never the single-agent baseline, and its `--min-top1` is calibrated to the measured 0.67 rather than set at 1.0 | Two faults, both found when the gate failed the first push after the comparison. Gating the baseline fails the build precisely when the comparison *works*: that arm exists in order to score worse. And 1.0 was calibrated when the only committed report was one easy scenario, so the first mixed-difficulty suite -- two answered exactly, one not -- read as a regression. A gate nobody can pass gets switched off, which is worse than one set honestly; this one is set a little under what has been measured and is raised when the measurement improves. Checked that it still fails: a stricter threshold, an impossible one, and `GATE_VARIANT=single` all return non-zero |
| 2026-12-29 | `merge.py` writes `latest.json` as well as its own named report | `latest.json` was whatever invocation ran last. After the comparison that was a two-scenario diagnostic re-run whose only scorable scenario was the one both arms got wrong, so the gate read 0% top-1 and failed CI on a number that was never the result of anything. The merged file is the comparison of record, and the thing that serves `/agent/evals/latest` should be the record rather than the most recent command |
| 2026-12-30 | The Deploy workflow builds every image for **both** `linux/amd64` and `linux/arm64`, each on a native runner, and a manifest job joins them and asserts both architectures are present | The images were amd64-only: `runs-on: ubuntu-latest` with no `platforms:` key, and nothing in the compose file or the runbook pinned or warned about architecture. An Oracle Ampere host -- the shape the whole deploy was aimed at -- would have pulled them and died with `exec format error` on first boot, after a green workflow. Native runners rather than QEMU because `apps/firebreak/Dockerfile` *runs* Python at build time to bake the ONNX retrieval models in, and emulating `onnxruntime` to do it is slow and apt to die outright; GitHub's arm64 runners are free for public repositories. The assert step exists because a manifest listing one architecture is silent until a host pulls it |
| 2026-12-30 | The public demo may land on `VM.Standard.E2.1.Micro` (x86, 1 OCPU, 1 GB) instead of an A1, and that is accepted rather than waited out | Measured, not assumed: 167 consecutive launch attempts over 19 hours returned `Out of host capacity` in Mumbai AD-1, and a manual x86 micro attempt returned the same, so the shortage spans both hardware fleets rather than ARM alone. The tenancy's A1 quota is not the constraint -- 41 cores available, 0 used. 1 GB is tighter than the ~1.5 GB the runbook quotes, but that figure is the full stack: the embedder and reranker load lazily and `DEMO_MODE=replay` never calls retrieval, so the demo is a read-only API over Postgres and the ONNX models never load at all. Redeploying to a better shape later is one click of the workflow, so an adequate server now beats a good one never |
| 2026-12-30 | The public demo is hosted on Google Cloud `e2-medium`, not Oracle Always Free | Oracle was tried 193 times over 22 hours across three free shape configurations and both its ARM and x86 fleets; every attempt returned `Out of host capacity` in `ap-mumbai-1`, with 41 A1 cores of quota available and 0 used, so the constraint was physical hardware and not the account. The home region cannot be changed and Always Free exists only there. GCP's 90-day $300 credit buys a 4 GB machine now, and `e2-micro` in `us-central1` is free indefinitely after that, so the demo has a path that does not expire. `docs/HOSTING.md` records the move, the deadline and the three ways out |
