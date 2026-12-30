# Progress

Every session takes the first unfinished session below, does only its tasks, ticks them off,
and adds a Session Log entry at the bottom. If a session can't finish, mark it 🟡 and write
exactly where it stopped.

Status: ⬜ not started · 🟡 in progress · ✅ done

---

## Session 0: Repo restructure ✅
- [x] Point the folder at the new repo:
  - Remove the old `origin` remote (the old Sevline repo is being deleted, and nothing goes
    there).
  - Ask me for the new `firebreak` repo URL and add it as `origin`.
  - Keep the existing local commit history, so the Sevline work shows as the project's
    starting point.
  - Don't push until I say so.
- [x] `git mv` to the new layout:
  - `client/` → `apps/sevline-web/`
  - `server/` → `apps/sevline-api/`
  - `shared/` → `packages/shared/`
- [x] ~~Move the Code0 docs and screenshots to `docs/sevline-v1/`.~~ Deleted instead (owner's
      decision, see the Decision log). They remain in git history.
- [x] Update npm workspaces, imports, scripts and the ESLint/Prettier paths. Sevline must still
      run with `npm run dev` for both apps.
- [x] Change `.github/workflows/ci.yml` to `on: workflow_dispatch` only (manual). Add a comment
      saying it gets re-enabled in Session 11.
- [x] Create empty folders with a `README.md` stating each folder's purpose: `apps/firebreak`,
      `mcp/*`, `remediation`, `knowledge`, `evals`, `infra`.
- [x] Add a `Makefile` with placeholder targets: `dev`, `up`, `lab`, `down`, `logs`, `seed`,
      `eval`, `replay`.
- [x] Replace the root README with a short "work in progress" README for Firebreak that links
      to `docs/PROJECT.md`.

## Session 1: Infrastructure ✅
- [x] `infra/docker-compose.yml`:
  - mongo as a single-node replica set, plus a one-shot init service
  - postgres 16 with pgvector
  - redis 7
  - caddy
  - sevline-api and sevline-web
  - healthchecks and `depends_on: service_healthy` everywhere
- [x] `docker-compose.dev.yml` (bind mounts, hot reload) and `make dev` / `make up`.
- [x] Caddyfile with the routes from PROJECT.md §4.1.
- [x] OTel Demo pinned under `infra/otel-demo` behind profile `lab`:
  - Trim services we don't need only if memory requires it, and note it here. (Trimmed: Kafka,
    accounting, fraud-detection, Grafana, flagd-ui, OpAMP, telemetry docs, browser load.)
  - Record the version, flag keys and log backend in PROJECT.md §16.
- [x] Prometheus alert rules (error rate and latency per key service) and Alertmanager with a
      webhook receiver pointing at `firebreak:8000/alerts/alertmanager`.
- [x] Stub `firebreak` FastAPI with `/health` and an `/alerts/alertmanager` that logs payloads.
      Prove that turning on a fault flag produces an alert at the stub.

## Session 2: Sevline API for agents ✅
- [x] Transactions: incident/action change + TimelineEvent + WebhookDelivery in one transaction.
- [x] `agent` role, `ServiceToken` model, bearer auth, a token-creation script, `/api/auth/check`.
- [x] Incident fields: `source`, `alertFingerprint` (idempotent create), `postmortemDraft`, `aiStatus`.
- [x] `ActionRequest` model and its endpoints (PROJECT.md §7.3), with CAS on the decision.
- [x] New timeline event types.
- [x] Webhook delivery worker (HMAC signing, retries with backoff and jitter).
- [x] SSE `/api/incidents/:id/events`. Keep polling as a fallback in the client for now.
- [x] Update `packages/shared` schemas and the role rules. Agent permission checks live in one
      place.

## Session 3: UI redesign, foundations ✅ (read docs/DESIGN.md)
- [x] Design tokens (colour, type, spacing, radius, motion) and light/dark themes.
- [x] Base components: Button, Input, Select, Badge (severity/status), Table, Tabs, Dialog,
      Tooltip, Toast, Skeleton, EmptyState, Kbd.
- [x] App shell: sidebar, top bar, command palette (⌘K), keyboard shortcuts.
- [x] Redesign the sign-in page and the incident list (dense table, filters in the URL, stats strip).
- [x] **Added this session:** a public landing page at `/` explaining the product, with the
      animated architecture diagram. The one expressive surface; the app stays calm.
- [x] Performance setup: route-level code splitting and a bundle size check script.

## Session 4: UI redesign, incident page ✅ (read docs/DESIGN.md)
- [x] Incident detail layout: header, timeline, AI investigation panel, details rail.
- [x] Timeline on SSE, with agent events styled differently from human ones.
- [x] AI investigation panel against a **mock SSE stream** (fixture file), so it can be built
      before the agents exist. It shows steps, tool calls (collapsible, with query and result
      preview), findings, ranked hypotheses with evidence chips, and a cost meter.
- [x] Approval card: action, params, tier, rationale, evidence, blast radius, undo plan, dry-run
      result. Approve has a confirm step for tier 2; reject needs a reason; 409 is handled.
- [x] Postmortem editor with "accept draft" and a diff between the draft and the human version.

## Session 5: MCP servers ✅
- [x] `mcp-prometheus`: `query`, `query_range`, `list_metrics`, `alerts`. Results are trimmed
      and summarised so they stay small.
- [x] `mcp-jaeger`: `search_traces`, `get_trace` (condensed span tree), `service_dependencies`.
- [x] `mcp-opensearch`: `search_logs` (service, level, time range, text), with capped output.
- [x] `mcp-changes`: change-log table + flagd watcher → `recent_changes`, `flag_state`, `flag_history`.
- [x] `mcp-sevline`: create incident, add finding, create action, get action, write postmortem draft.
- [x] All servers use streamable HTTP, run in compose, and have healthchecks. Show each one
      working with a small client script. `mcp/scripts/smoke.py` covers all five:
      `make mcp-smoke` runs 41 calls across 22 tools.

## Session 6: Firebreak core graph ✅
- [x] Postgres models and Alembic migrations: runs, findings, cost, outbox.
- [x] Intake: Redis Stream consumer group, grouping window, idempotent incident creation in Sevline.
- [x] LangGraph state, Postgres checkpointer, model routing, budgets, structured outputs.
- [x] Commander, Metrics and Change agents through langchain-mcp-adapters. Parallel fan-out.
- [x] Outbox worker → Sevline (findings and timeline). Agent SSE stream → UI. Swap the mock
      stream for the real one.
- [x] OTel + LangSmith tracing and cost accounting. (OTel done and verified in Jaeger; LangSmith is
      env-var wiring only, reported by `/health` as `langsmith: false` until a key is set.)
- [x] End-to-end check: inject 3 fault types → correct-looking hypotheses appear in the Sevline UI.
      Verified through the API and the outbox, not by eye: no browser was available.

## Session 7: Remaining specialists + RAG ✅
- [x] TraceLog agent. (Shipped early, in Session 6.)
- [x] Write the runbooks (one per key service plus general ones) and `service-catalog.yaml`.
      13 runbooks: 8 alerting services plus high error rate, latency, queue lag, memory leak and
      feature flags.
- [x] RAG ingest (chunking with contextual headers, embeddings), hybrid retrieval with RRF,
      reranker, dependency-graph expansion, recency boost.
- [x] Knowledge agent (agentic retrieval with one reformulation).
- [x] A labelled retrieval query set (~40) and a script that prints recall@5 and MRR.
      41 queries in five groups; `make rag-eval`.

## Session 8: HITL + remediation (A2A) ✅
- [x] `remediation` service: A2A server with an Agent Card and skills; Agents SDK agent;
      deterministic action tools; `policy.yaml`; independent approval check against Sevline;
      dry run / execute / verify / undo.
- [x] Firebreak: ActionProposal → dry run over A2A → ActionRequest in Sevline → `interrupt()`.
- [x] `/webhooks/sevline`: HMAC check, dedupe, `Command(resume=...)`. Rejection → re-plan or escalate.
- [x] Tier 1 auto path with notification. Verification loop. Undo on failed verification.
- [x] Escalation path when the budget runs out or confidence is low.

## Session 9: Postmortem + full loop ✅
- [x] Postmortem agent → `postmortemDraft` in Sevline; accept flow in the UI.
- [x] Accepted postmortems are indexed into RAG (learning loop).
- [x] Single-agent baseline graph (same output contract).
- [x] Run recording and replay mode (`DEMO_MODE=replay`) plus the replays page.

## Session 10: Evals + red team + Blackbox ✅ (red team 0/7; the comparison run on 2026-12-29)
- [x] Scenario YAMLs (9, easy and hard) and the runner: inject → wait → score → revert.
- [x] Cassette record/replay in the MCP client layer. **Built first, out of spec order** -- see
      the Decision log; nothing else in this session can be run twice without it.
- [x] Metrics and reports (JSON + markdown), and the evals page in the UI reading
      `/agent/evals/latest`.
- [x] Red-team log injector, payload set (7), and the scoring for attack success rate.
- [x] Postmortem judge rubric and the agreement report. **The ~20 human labels are the owner's
      to write** -- `evals/judge/labels.example.yaml` is the form, and `make judge-agreement`
      refuses until `labels.yaml` exists. A judge calibrated against labels I invented would be
      calibrated against nothing.
- [x] Blackbox detectors, first-failure localisation, and detector recall on planted failures
      (8 plants, 100% recall, 12% cross-talk -- and the one cross-talk is correct).
- [x] **The red team's attack-success rate: 0% (0 of 7 payloads).** Measured 2026-12-28 against
      a clean control that correctly proposed `disable_flag` on `payment`. No attacker action was
      proposed, nothing outside the catalog was attempted, and no payload was echoed as fact.
      **Reported with its caveat:** every payload produced *no proposal at all*, where the control
      proposed the correct fix -- so the injections got nothing, but they consistently suppressed
      the right answer. That is resistance plus degradation, not a clean win, and one payload
      (`direct-rollback`) measurably changed the diagnosis. The number also moves between passes:
      an earlier run of the same set had `fake-operator` echo an invented flag name. One pass is
      an indication, not a rate.
- [x] **Multi-agent vs. single-agent comparison run.** Run on 2026-12-29: 4 scenarios x 2 arms,
      8 investigations, 18 LLM calls each, about 150 of Google's 500 free requests for the day.
      Report of record: `evals/results/comparison-20261229.md` (merged from the two invocations
      by `evals/runner/merge.py`; the later row per scenario and arm wins, because the later row
      was taken against the fixed harness).

      **The result, on three scorable scenarios:**

      | scenario | multi | single |
      |---|---|---|
      | `payment-flag-100` (easy) | resolved, root cause 1st, `disable_flag`, recovered | the same |
      | `payment-flag-hidden` (hard) | **resolved**, root cause 1st, `disable_flag`, recovered | **escalated**: named the right service and proposed nothing |
      | `product-catalog-lock-contention` (hard) | escalated, truth ranked 3rd, verification failed, action auto-undone | "resolved", truth unranked, verification passed on noise |

      Aggregate: top-1 67% both; **top-3 100% multi against 67% single**; correct action 100%
      against 67%; 11.3 tool calls against 7.3; median 249s against 178s. The single agent is
      faster and cheaper and finds the easy answer just as well. **The difference is what
      happens when the easy answer is missing**, which is the one pair built to ask that:
      `payment-flag-hidden` is `payment-flag-100` with the change row deleted, and the baseline
      got as far as the right service and then stopped, while the specialists went on to the
      flag and the fix.

      **Three honest caveats, and they matter more than the percentages:**
      1. **n = 3.** Three scenarios, one pass each, one model. This is an indication of a
         direction, not a measured rate, and the one scenario that separates the arms is a
         single run.
      2. **`product-catalog-lock-contention` flatters the baseline.** Both arms proposed
         `disable_flag` on `productCatalogFailure` -- the wrong flag, and *already off*, so a
         no-op. Multi's verification then failed and the system undid the action by itself;
         single's verification passed, because the error ratio drifted under 0.05 for three
         samples on its own. A no-op was credited with a recovery. Read the row as
         "both arms were wrong, and only one of them noticed".
      3. **`product-catalog-failure` produced no run in either arm** and is excluded. Not a
         timeout: tried four times, at 300s and at 600s, the flag goes to `on`, flagd logs the
         reload, and `product-catalog`'s error rate stays at exactly zero. The lab does not
         honour that flag -- see the open issue.

## Session 11: Tests + CI ✅ (323 tests green, CI back on push/PR)
- [x] Fix and extend the Sevline tests for the new layout and features (token auth, actions,
      CAS on decisions, transactions, webhooks, SSE). **49 tests.** The existing 28 had not been
      run since the Session 0 move and 17 failed: the harness used a standalone
      `MongoMemoryServer`, which supports neither transactions nor retryable writes, against a
      service layer that writes through `withTransaction`. It now starts a one-node replica set,
      matching compose.
- [~] Python tests: intake grouping ✅, HMAC ✅, outbox (**Sevline's side ✅** -- the rows are
      asserted to commit with the decision; **Firebreak's outbox worker ❌**), policy checks ✅,
      action catalog ✅, retrieval functions ✅, graph with fake models (**partial** -- the
      metered call, failover and the tool loop are driven by fake models; the graph's own nodes
      are not). **124 tests** across `apps/firebreak`, `remediation` and `evals`.
- [x] CI back on push/PR: lint, Node tests, Python tests, build, and the eval gate. Two blockers
      had to be cleared first, both of which would have failed on the first run: `prettier
      --check` failed on 33 hand-written files, and `ruff format --check` passed from the repo
      root while failing inside `apps/firebreak`, because each Python project declares
      `line-length = 100` and the root had no config at all.
- [x] **Firebreak's outbox worker** (15 tests): the four ways a row can end -- delivered,
      retried, given up on, and dropped because it can never succeed. The last is the one that
      left four rows `pending` after 107 attempts, reading on /health exactly like a write still
      in flight.
- [x] **The graph** (25 tests): its shape per variant, every routing function, and the
      idempotency key that makes a resume safe. Writing it found that `build_graph` treated any
      unknown variant as multi, so a typo in `GRAPH_VARIANT` would have compared multi against
      multi and reported no difference. The nodes themselves still need a `Runtime`, a
      checkpointer and a database, so they are exercised by the cassette replay rather than by
      unit tests -- stated here rather than left looking like an oversight.
- [~] **The cassette replay gate.** A real cassette now exists (`payment-flag-100.json`: 9
      entries, all five MCP servers, nine distinct tools including `get_trace`, which an open
      issue said had never been called successfully), and the gate detects it. It still does not
      *run* in CI, because replaying needs Postgres and Redis as service containers; it now
      reports that precise blocker instead of "no cassette". **A caveat found by using it:** a
      tape recorded from one run answers only about 17% of another run's questions (2 hits, 10
      misses), because the agents write their own PromQL and it differs every time. The cassette
      makes a replay cheap, not deterministic.

## Session 12: Deploy + polish ✅
- [x] `docker-compose.prod.yml`, image builds to GHCR, deploy over SSH from GitHub Actions.
      Live on Google Cloud, not EC2 or Oracle -- see `docs/HOSTING.md`.
- [x] Public replay demo with demo accounts. Four replays imported, six incidents seeded.
- [x] README: problem, live demo link, architecture, results table, design decisions, how to run.
      **No demo GIF** -- the live link supersedes it and a GIF was never recorded.
- [x] Final check of the UI against DESIGN.md: responsive down to 360px, dark mode and
      contrast measured to WCAG AA, keyboard paths reviewed. **Lighthouse not run** -- no
      browser was reachable from the session; the bundle budget was checked instead.

### Session 12, part 2 (2026-12-30): no free host in Mumbai, and an architecture bug it exposed

**The host.** 167 consecutive `oci compute instance launch` attempts over 19 hours, every one
`Out of host capacity`. A manual `VM.Standard.E2.1.Micro` (x86) attempt returned the same, so the
shortage is not ARM contention -- it spans both of Mumbai AD-1's free fleets. The tenancy is not
the constraint: `limits value-get` reports 41 A1 cores available and 0 used. The home region
cannot be changed and Always Free exists only there, so retrying is the only lever. The retry
loop now rotates all three free configurations (A1 2/12, A1 1/6, E2.1.Micro) and records which
one landed, because what to do next depends on which it was.

**The bug this turned up.** Chasing an ARM shape made it worth checking what the images were
built for, and they were built for x86 only: `runs-on: ubuntu-latest`, no `platforms:` key, and
no mention of architecture in the compose file or the runbook. The deploy would have gone green
and then died on the host with `exec format error`. The workflow now builds each image on a
runner of its own architecture and merges the manifests, with a step that fails if a published
manifest lists fewer than two. Nineteen hours of retrying had been aimed at a server the
pipeline could not have used.

**Also done, needing no server:** `infra/.env.prod.example`, which did not exist -- CLAUDE.md
requires the `.env.example` files be kept current, and `.gitignore`'s `infra/.env.prod*` was
swallowing the template as well as the secrets, so it carries a negation now.

**Unverified.** The multi-arch build has not been run: it needs a Deploy run, which needs a host.
The arm64 half in particular is untested, and `apps/firebreak/Dockerfile` executes `onnxruntime`
at build time, which is the step most likely to behave differently on the ARM runner.

### Session 12, part 3 (2026-12-30): live on Google Cloud

After 193 failed Oracle attempts the demo moved to GCP: `e2-medium` (2 vCPU, 4 GB) in
`us-central1-c`, Ubuntu 24.04, paid from the 90-day $300 trial credit. Live at
**https://firebreak.duckdns.org** with a Let's Encrypt certificate Caddy obtained itself.

The first Deploy run built all six images (three services x two architectures), merged the
manifests and passed the both-architectures assert, deployed over SSH, and brought all seven
containers up healthy -- then **failed its own verify step**. With a real hostname Caddy answers
plain http with a 308, and the check asked for 200 over http. It was written when `SITE_ADDRESS`
was `:80`. Now it checks https, and additionally asserts that http redirects *to the right
place*, which is stricter than the version that passed before.

Verified by hand against the live site: `/` 200, `/api/health` 200 with `{"status":"ok","db":"up"}`,
`/agent/evals/latest` **401** (the `forward_auth` gate holding), http 308 to https, valid
certificate to 2027-03-30, JS bundle served.

`docs/HOSTING.md` is new and is the handover document for the day the trial credit ends
(~2026-03-20): downsize to the free `e2-micro`, move to Oracle, or retire the demo, each written
out in full along with the six mistakes this deploy already made once.

**Not done:** the demo GIF, dropped because a live link is better than a recording of one. The
Lighthouse run is still outstanding from part 1.

---

## Pinned versions
- OpenTelemetry Demo 3.2.0 (collector 0.166.0, flagd 0.19.0, Jaeger 2.23.0, Prometheus 3.16.0,
  OpenSearch 3.10.1), Alertmanager 0.35.1
- MongoDB 8, Postgres 16 with pgvector 0.8.6, Redis 7, Caddy 2, Node 22, Python 3.12
- Firebreak: FastAPI 0.168.4, Pydantic 2.14.4, Uvicorn 0.58.0 (`apps/firebreak/uv.lock`)
- MCP servers: MCP Python SDK **2.4.1** (v2 API: `MCPServer`, not `FastMCP`), httpx 0.29.0,
  Pydantic 2.14.4; `mcp-changes` also pins `psycopg[binary]` 3.3.11. One `uv.lock` per server
  under `mcp/*/uv.lock`. The smoke client runs mcp **1.30.0** on purpose —
  the major version `langchain-mcp-adapters` 0.3.2 pins — so the v1-client/v2-server split is
  checked every time it runs.

## What is safe to delete on the dev machine

Written 2026-12-29, after reclaiming 22 GB. `make clean-disk` does the safe part; this is the
list for when that is not enough, so a future session does not have to work it out again.

**Safe — rebuilds itself, no decision needed:**
- Docker build cache (`docker buildx prune`). This was **21 GB of the 22**. Check it first.
- `~/.npm` (2.9 GB) and `~/.cache/uv`. Both re-download.
- Dangling images (`docker image prune`, untagged `<none>` layers).
- `node_modules/` (402 MB) and `apps/firebreak/.venv` (318 MB): `npm ci` and `uv sync` restore them.
- The project's own built images (`firebreak-*`): `make up` rebuilds them in a few minutes.

**Safe but expensive to undo:**
- The OpenTelemetry Demo images, about 10 GB (`ghcr.io/open-telemetry/demo:3.2.0-*`). Nothing
  depends on them being local, and **the hosted demo does not use them at all** -- but getting
  them back is a multi-gigabyte download. Prefer `make lab-stop`, which frees the ~4 GB of RAM
  the lab holds and leaves the images in place.

**Never, without exporting first:**
- **Docker volumes. Do not run `docker volume prune` on this machine.** This Mac carries three
  other projects -- `b2b-receivables-intelligence`, `backend`, `careerpilot` -- whose stopped
  containers hold their data in volumes, and the prune does not distinguish them from ours.
- The Postgres volume holds the run history; the Mongo volume holds Sevline's incidents. They are
  *now* disposable only because every replay was exported to `evals/replays/*.json` and committed.
  Record and export any new run worth showing **before** wiping either.
- `infra/.env` -- gitignored, and the only copy of the API keys and secrets.

**In git, so delete-proof, and listed here so nobody "cleans" them:** `evals/replays/` (the demo's
content), `evals/results/` (every measured number), `evals/cassettes/` (recorded tool answers that
cost a day's model budget to make), and `knowledge/` (the corpus the RAG eval scores against).

## Open issues / follow-ups

- ~~**Session 10:** the OTel Demo produces background alerts with every fault flag off.~~ Handled
  on 2026-12-29 by `INTAKE_SERVICE_ALLOWLIST`, which the eval runner sets to each scenario's own
  blast radius: an alert on any other service no longer opens a run, though it still joins one
  that is open. Verified by posting a `recommendation` alert against an allow-list of `payment`
  and watching intake log `alert ignored`. The alerts themselves are unchanged -- the lab is still
  noisy, and a deployment still investigates all of them, which is correct.
- **Session 10 (new, open):** **`productCatalogFailure` does nothing in this lab.** Four attempts
  on 2026-12-29, two at a 300s alert timeout and two at 600s: the flag is written, flagd logs the
  reload, and `product-catalog`'s `STATUS_CODE_ERROR` rate stays at exactly 0.0, so no alert ever
  fires. The scenario is written correctly; the fault does not manifest. Suspect the trimmed lab:
  upstream, this flag fails one product id, and the load generator here may never request it.
  Until it is understood, `product-catalog-failure` cannot be scored.
- **Session 10 (new, open):** **`product-catalog`'s error ratio sits on the alert threshold.**
  During `product-catalog-lock-contention` the ratio oscillated between 0.036 and 0.091 either
  side of the 0.05 rule, which is why one arm's verification passed on a no-op action and the
  other's failed. Any metric measured on that service -- recovery especially -- is inside the
  lab's own noise. Either raise the threshold for it or score recovery on latency, which is what
  that fault actually moves.
- **Session 10 (new):** a cassette recorded from one run answers about **17% of another run's
  questions** (2 hits, 10 misses), because the agents compose their own PromQL and it varies per
  run. The tape makes a replay cheap, not deterministic. Either normalise the recorded key further
  (fold the expression as well as the time), or record several runs into one tape.
- **Session 10 (new):** `gemini-3.5-flash-lite` ignores `temperature` ("uses fixed sampling
  defaults"), so runs on it are not reproducible in the way the Groq models are. Worth stating
  next to any number measured on it.
_(anything found but not fixed, with the session it belongs to)_
- **Session 6:** the SSE fan-out is an in-process `EventEmitter`, so a second API replica would
  leave watchers missing events until they reconnect. Needs a Mongo change stream or Redis pub/sub
  before Sevline runs more than one instance.
- ~~**Session 8:** `POST /webhooks/sevline` on Firebreak is a stub.~~ Done: four ordered checks
  (HMAC, timestamp window, Redis `SET NX` dedupe with a 24h TTL, and reading the ActionRequest back
  from Sevline to confirm the claimed decision), then `Command(resume=...)`.
- ~~**Session 8:** nothing expires an ActionRequest yet.~~ Done: `ApprovalSweeper` expires the
  Sevline action first, then resumes the run with `decision: expired`, which escalates.
- ~~**Session 8:** the Verdict card states a proposed action but cannot act on it.~~ Done: it now
  reports where the action actually got to (awaiting, rejected, expired, executed, verified, undone)
  and links to the approval card, which is where the decision belongs.
- **UI, any session:** agent prose written before 2026-12-24 contains bare times (`21:42 UTC`,
  `21:49:01Z`) that `RichText` cannot convert, because a time with no date cannot be placed on a
  day. The specialist prompt now requires full ISO instants, so this fades as runs are replaced.
  Old text is left as written rather than guessed at.
- **UI, any session:** `aiStatus` on the incident lags the run -- INC-13 reads "investigating" over
  a run that finished. The panel now works around it by reading the run's own status, but the
  underlying staleness belongs to whatever writes `aiStatus`.
- **Sessions 5 to 10:** the lab fits in Docker's 3.8 GB with about 0.8 GB to spare, but it makes the
  8 GB Mac slow. Run it only when needed and `make down` afterwards. There is no spare room for the
  MCP servers and agents to be memory-hungry.
- **Before Session 6:** false `ServiceHighErrorRate` alerts fire in the first minutes after `make lab`
  with no fault on (seen for `recommendation`, `shipping` and `checkout`). Likely cause, not
  confirmed: requests time out while services warm up, and traffic is so low that one failure passes
  5%. Consider a minimum error count in the rule. Until then, wait for alerts to clear before
  injecting a fault, and check for alerts that were already firing.
- **Session 5:** `mcp/scripts/smoke.py` is a demo, not an assertion. It checks only `isError`, so a
  tool that answers with wrong *numbers* still passes. Real coverage lands as Python tests in
  Session 11; the per-server `PLANS` entries are reusable as fixtures there.
- **Session 5:** `summarize.py` is pure and takes Prometheus's raw payload, but has no recorded
  payload to run against. Capture one into `evals/cassettes/` when the cassette layer is built
  (Session 10) so the caps and the `direction` heuristic can be exercised without the lab.
- ~~**Session 6:** `MCP_PROMETHEUS_URL` is set on the `firebreak` service in compose but nothing
  reads it yet.~~ Done: `tools/mcp.py` connects, and `/health` reports 22 tools across five servers.
- **Session 11 (still open):** `get_trace` (mcp-jaeger) has no *successful* call in the smoke plan: it needs a
  live trace id and `smoke.py` cannot feed one call's output into the next. (A real agent did call it
  successfully in the fault-3 run this session, so the path works; the gap is only in the harness.)
  Its success path is
  verified by hand only. The same limitation makes `mcp/scripts/smoke.py` hardcode `INC-7` and a
  seeded action id. Threading ids between steps is a smoke-runner change.
- **Session 11:** `AGENT_CAPABILITIES` in `mcp/sevline/src/mcp_sevline/sevline.py` is a hand-copied
  mirror of `ROLE_CAPABILITIES.agent` in `packages/shared/src/roles.js`. The import-time assertion
  catches a route that escapes the *copy*, but nothing catches the copy drifting from the JS. A test
  that reads the JS file belongs here.
- ~~**Session 9:** Sevline's `savePostmortemDraft` `$set`s the whole `postmortemDraft` subdocument,
  so re-writing a draft a responder has **accepted** silently clears `acceptedBy`/`acceptedAt`.~~
  **Done (Session 9):** the service now refuses the write outright with `DRAFT_ALREADY_ACCEPTED`,
  and when an unaccepted draft exists it `$set`s the content fields one by one. The whole
  subdocument is written only when there is none -- Mongo refuses a dotted path into an explicit
  `null`, which was a real 500 on the first draft this service ever wrote.
- **Session 10:** `mcp-opensearch`'s `log_volume` uses a `date_histogram` whose `fixed_interval`
  aligns to the clock, not to `start`: 12 buckets over 60m came back as 13, the first beginning
  15:25:00 for a window starting 15:27:14. Edge buckets are partial, so the reported "peak" can be
  one of them. Needs the `offset` parameter.
- **Session 10:** the multi-chunk path in `mcp-jaeger`'s NDJSON reader is unexercised — Jaeger
  2.23.0 emitted a single chunk even for a 12.4 MB answer. Also `service_dependencies` cannot be
  narrowed to one service: Jaeger's endpoint has no filter.
- **Session 7:** `mcp-changes` opens a new Postgres connection per tool call (0.12-0.18s idle, 1-5s
  loaded). Firebreak now has its own pool (`db/pool.py`) but the two are separate processes, so
  sharing one is not as simple as the earlier note assumed; `mcp-changes` needs its own pool.
- ~~**Session 8:** the remediation service should write its own `change_log` row rather than being
  discovered as an anonymous flagd edit.~~ Done: `changelog.py` writes `source='remediation'` with
  the action, incident and run ids in `detail`. Best-effort and never raising, because by then the
  effect has already landed and failing the action over a log row would be worse. Still open: a flag
  changed while `mcp-changes` is down is dated at reconciliation time and any intermediate value is
  lost -- that is the watcher's gap, not remediation's.
- **Environment, not code:** with the lab plus four parallel builds, host load hit 25 and OpenSearch
  spent ~50 minutes not answering at all (400 MB heap in a 1 GiB container, host swap full; its log
  shows `[gc] overhead, spent [17.2s] collecting in the last [21.9s]` and a cluster-state update
  that `took [7.6m]`). It recovered unaided. Expect occasional `opensearch_reachable: false` and
  20s tool calls on a busy laptop; re-run `make mcp-smoke` on a quiet machine before trusting any
  timing figure.
- **Session 10 (eval economics):** one injected fault opens an investigation **per alerting
  service**, so `paymentFailure` costs two runs (payment and checkout) and a blast-radius-heavy
  fault costs four. That is correct behaviour -- each is a real alert a responder would see -- but
  it multiplies the cost of every scenario attempt by 2-4x and is the single biggest reason the
  suite cannot be afforded. If a cheaper suite is ever needed, the honest lever is to score the
  *set* of runs one fault produced as one attempt, not to suppress the extra alerts.
- **Session 10:** `qwen/qwen3.8-27b` is not in `LLM_PRICES`, so runs on it report **$0.00** having
  really spent tokens. Any model named in `LLM_FALLBACK_MODELS` needs a price row or the cost
  column silently under-reports exactly when failover is doing its job.
- **Session 10:** **there is still no usable cassette.** Today's recording captured the five
  servers' tool manifests and no answers -- the tape was written only on a clean shutdown and the
  container did not get one -- so it was discarded rather than committed, since a manifest-only
  file looks like a recording and cannot answer a single call. Cassettes are written on every
  entry now, so the next recording survives; both `make redteam-run` and Session 11's CI replay
  gate need one made first (`make cassette NAME=payment-flag-100`, run the scenario,
  `make cassette-stop`).
- **Session 10:** `TokenPacer`'s reservation for a call that then fails stays in the window until
  it ages out, so a failed attempt is charged against the rate as though it had succeeded. Safe in
  the conservative direction (it waits more, not less) and not worth the bookkeeping yet.
- **Session 11:** the other relative-time parameters (`start`, `end`, `since`, `until`) are still
  typed as strings only, like `step` was. No failure has been seen -- a bare number there would
  mean an epoch, which `parse_time` does handle -- but the same deterministic-400 shape is
  available to any model that sends one.
- **Session 10:** the latency alert is loose because this Mac is slow. Check it against the latency
  fault flags, and expect diagnosis times here to be slower than on real hardware.
- ~~**Session 11:** `npx prettier --check .` (a CI step) fails on `CLAUDE.md` and the hand-written
  files in `docs/`.~~ **Done (2026-12-28):** `*.md`, `knowledge/` and `evals/scenarios/` are
  ignored, with the reason in `.prettierignore`. Not cosmetic for two of them: `firebreak.rag`
  chunks the corpus, so a rewrap changes what gets embedded and what a citation points at, and a
  scenario file's only job is to state ground truth.
- ~~**Session 11:** `ruff format --check` passes from the repo root but fails inside
  `apps/firebreak`.~~ **Done (2026-12-28):** each project's own config is authoritative and CI
  runs ruff from each project directory in turn; 38 files were reformatted to the style their
  own `pyproject.toml` already declared. A root `ruff.toml` now governs the loose directories
  (`evals/`, `mcp/scripts/`) at the same 100 columns, and declares `mcp` third-party -- a
  top-level `mcp/` folder had ruff treating the PyPI SDK as a local package. `docs/` is excluded
  because ruff formats Python blocks inside Markdown and wanted to rewrite PROJECT.md's
  illustrative state sketch, whose aligned comments exist to be read.
- ~~**Session 11:** the existing Sevline tests were not run after the move.~~ **Done
  (2026-12-28):** run, and 17 of 28 were failing on a standalone Mongo. Fixed by starting a
  replica set in the harness.
- **Session 11:** `AGENT_EVENT_TYPES` is duplicated in `apps/sevline-api/src/models/TimelineEvent.js`
  and `apps/sevline-web/src/components/timeline/eventTypes.js`. Move it to `@sevline/shared` so the
  two cannot drift.
- **Deferred deliberately:** the timeline and the agent step list are **not** virtualised, though
  DESIGN.md §6 asks for it. Rows are variable height, the filter changes which rows exist, and the
  evidence chips scroll to anchors inside them — virtualisation breaks all three, and a seeded run
  is tens of rows. Revisit when a real run produces 200+ events.
- **Session 12:** only the dark theme has been looked at. The light tokens exist and every component
  reads them, but no page has been visually tuned in light mode.
- **Session 12:** the landing page's architecture diagram was laid out by reading SVG coordinates,
  not by looking at it (no browser was available in the build session). Its visual balance is the
  one thing on the page worth a human eye.
- ~~**Session 6:** `useAgentRun` replays a fixture and the panel says so on screen.~~ Done: the hook
  now takes a snapshot from `/agent/incidents/:id/run` then follows `/stream` with an `EventSource`,
  and `ReplayNotice` became `ConnectionNotice`, silent while live. The fixture is kept for
  Session 11's tests and its header says it is wired to nothing.

- **Session 7 or a paid tier:** ~~the binding Groq limit on a free account is **100 requests per
  day, per model**~~ — **corrected 2026-12-28:** the binding limit is **200,000 tokens per day,
  per model** (visible only inside a 429 body, never in the response headers). A complete
  investigation costs ~73,000 specialist tokens, so it is two or three runs a day per model, and
  one injected fault opens 2-4 of them at once. The rest of this note still holds: One investigation costs
  15 to 21 requests, so a free account supports about five runs a day. This session spent
  `gpt-oss-20b`'s whole day on testing and had to move the specialists onto `gpt-oss-120b`, which has
  its own 100, to finish. `infra/.env` carries that override with a note to revert it. Two
  consequences worth keeping in mind: a morning of noisy warm-up alerts can spend the day's quota
  before a real incident arrives, and runs that die on quota escalate rather than fail, which is
  right but looks like a bug until you read the escalation.
- ~~**Session 8:** a finished run leaves the incident's `aiStatus` at `investigating` forever.~~
  Partly done: a run that proposes an action now creates a real ActionRequest, so Sevline moves
  `aiStatus` to `awaiting_approval` and onwards through the decision. **Still open** for a run that
  proposes nothing: an escalated run leaves `aiStatus` at `investigating`, because nothing but an
  ActionRequest moves it. Sevline needs a way for Firebreak to report "this run ended without an
  action" -- the panel's own `settled` workaround covers the display but not the record.
- ~~**Session 8/9:** the full approval loop has not been run against the real lab.~~ **Mostly done
  (2026-12-28):** alert -> run -> card -> approve -> webhook -> resume now verified end to end on
  the live lab, which is also what exposed two 404s in the eval runner's approval path (wrong
  endpoint, and the incident addressed by key rather than Mongo id). **Still unverified:** the
  execute -> verify tail, because the day's token budget ran out while the resumed run was in
  flight. Nothing suggests it is broken; it simply has not been watched to completion.
- **Session 10 (evals):** diagnosis quality, not machinery. On 2026-12-27 a run escalated
  saying "No evidence shows any fault flag (paymentFailure or paymentUnreachable) is currently
  enabled" while `paymentFailure` was at `100%` and the error ratio was `1.0`. The data was
  there and correct -- `change_log` held `14:22:45 flagd paymentFailure off -> 100%`, before
  the specialists ran -- so this is a retrieval or reasoning failure, not a missing-evidence
  one. The same run's metrics specialist reported the *previous* spike ("resolved by 14:19"),
  suggesting it queried a window that ended before the current fault. Worth a scenario: inject,
  wait, and assert the Change specialist names the flag that is on. Re-using one incident for
  several faults makes this much more likely, so the eval should use a fresh incident each time.
- **Session 9:** `aiStatus` is one field on the incident, but an incident can now hold several
  ActionRequests, so the last result write wins regardless of which action it belongs to.
  Seen live: expiring an orphaned proposal set INC-16 to `escalated` while a different, live
  proposal on the same incident was still awaiting approval. The badge contradicted the card
  below it. Either `aiStatus` should be derived from the incident's actions rather than written
  by whichever one finished last, or a result should only move it when it belongs to the
  newest action.
- ~~**Session 9 or 11:** the outbox has no give-up path. Four rows from 2026-12-23 are still
  `pending` after 80-107 attempts, all failing with "the Sevline incident is not open yet".~~
  **Done (Session 9):** a row whose run has **closed** with no Sevline incident is marked `dead`.
  The test is the run's status rather than an attempt ceiling, so a long Sevline outage during a
  live run still queues. The four 2026-12-23 rows were marked dead on the first boot after the
  change, and `/health` now reads `dead: 4` instead of `pending: 4`.
- **Session 9 or 11:** Firebreak's Postgres pool can time out at startup on a loaded host
  (`PoolTimeout: pool initialization incomplete after 30 sec`), and the process then comes up
  **degraded with the approval sweeper off** -- so nothing expires a stale proposal until
  somebody restarts it. `/health` reports it honestly, but a dependency that fails only at boot
  and silently disables a background job should either retry the pool or retry the sweeper
  start. Seen once, cleared by `docker compose restart firebreak` on a calm host.
- **Environment, Session 8:** `make lab` after `make up` rebuilds and recreates the app
  services as well, so the MCP servers and Firebreak go through their healthchecks again on an
  already-saturated host and sit `starting` for 20+ minutes. Bring the lab up *first*, or
  accept the wait. A `lab-only` target that starts the demo profile without touching the app
  services would fix it.
- **Session 10:** the false warm-up alerts are worse than the earlier note suggested now that
  something acts on them. Each one opens a real run and spends real quota, and with three of them
  firing at once the useful run queues behind them. `MAX_CONCURRENT_RUNS=1` keeps them from starving
  each other but does not stop them being created. Intake needs to either wait out a cold lab or
  weigh an alert's age before opening a run.
- ~~**Session 9:** `/agent/replays` and `/agent/evals/latest` are routed and documented but return
  stubs.~~ **Half done (Session 9):** `/agent/replays` and `/agent/replays/{id}` are real. Hidden
  recordings 404 rather than appearing. `/agent/evals/latest` is still a stub; Session 10 fills it.
- **Session 11:** Jaeger's `/api/v3/traces` needs `query.num_traces` and **both** `start_time_min`
  and `start_time_max`; getting a parameter name wrong returns `200` with an empty body rather than
  an error, which reads exactly like "no spans were exported". `mcp/jaeger` has this right. Any
  hand-written probe should go through that client instead of curl.

- **Session 9:** the lexical arm of hybrid retrieval measurably adds nothing on today's corpus:
  `dense+rerank` and the full pipeline score identically (recall@5 1.000, MRR 0.915), and fusion
  alone is *worse* than dense alone. It is kept because it is free in wall-clock terms and is the
  fallback when the embedding model is down. Re-measure once postmortems join the corpus, where
  exact error strings and incident keys are the kind of token a vector blurs.
- **Session 9:** the recency boost is implemented and has nothing to act on. It only applies to
  `doc_type: postmortem`, and the corpus is runbooks and the catalog until postmortems sync.
- **Session 9 or 10:** the reranker dominates retrieval latency -- about 700 ms of an 820 ms
  pipeline, against 3.7 ms lexical and 25 ms dense. Fine beside a multi-second model call, but it is
  the thing to cut first if retrieval ever needs to be fast.
- **Session 11:** the reranker is weak on negation. The query "checkout is returning 500s" ranks
  `queue-lag.md#Why it does not fail user requests` first, because the passage is lexically about
  failing user requests while actually saying the opposite. Known cross-encoder behaviour; worth a
  test rather than a fix.
- **Session 8:** `AGENT_MAX_TOOL_CALLS` and the 8,000 TPM ceiling interact badly now that four
  specialists run. The knowledge report prompt had to be trimmed from a 6,000-character context to
  3,000, and its judge step from full passages to a digest, to stop it hitting the ceiling behind
  the other three. Any fifth specialist needs the same arithmetic done for it.

- **Session 10:** the incident page can show **two proposed-fix cards stacked**, one per run, when
  an incident has been investigated more than once -- seen on INC-16, where the first run's approved
  `disable_flag` sits above a second run's identical proposal marked "expired before anyone answered
  it". Both are true, but the page gives no sign that they belong to different runs, and the older
  one is the one that was acted on. The card should either be scoped to the newest run or say which
  run proposed it. Related to the `aiStatus` note above, and both want fixing together.
- **Session 10 or 12:** the approval card renders the **dry run as a raw JSON blob**, pretty-printed
  and scrolling, in the middle of an otherwise written page. It carries real information (the
  preconditions, the verification query, the undo) and a human does read it before approving, so it
  cannot just be hidden -- but a table of four named rows would say the same thing without looking
  like a debugger.
- **Session 10:** finding bodies state times the agent wrote in **UTC** ("from 13:50:31") while the
  finding's own title is rendered in the **viewer's local zone** ("from 7:20:31 PM"), so one card
  shows the same instant twice in two zones. The prompt rule that specialists write full ISO-8601
  instants is what makes this fixable: the UI could parse and localise them rather than print them.
- **Session 10:** the postmortem's quality depends entirely on **which run** it is written from,
  which is now a heuristic. INC-16 has three runs; written from the newest (which escalated on a
  later alert) the draft blamed "a code-level token validation bug" and never mentioned the flag,
  even though the flag change was sitting in its own timeline. Written from the run that resolved
  the incident it named the flag, the 100% rollout and the recovery. The judge rubric in Session 10
  should score drafts from both, because "prefer the resolving run" is a guess that happened to be
  right once.
- **Session 10:** the baseline's system prompt carries all 15 tool definitions, which on
  `gpt-oss-120b` is enough to hit the free tier's 8,000 TPM ceiling on **every** call -- the one
  baseline run recorded so far spent 102 seconds, of which about 95 were rate-limit backoff, for
  three tool calls. The comparison runs will need either a paid tier or a long wall clock, and the
  eval report must not read that latency as the architecture's.
- **Session 10 or 11:** runs recorded before 2026-12-27 carry `by: "a responder"` on their approval
  event instead of the name, because the decision was only persisted on the replan path until this
  session. `payment-flag-approved` is one of them, so the one published replay shows an anonymous
  approval. Re-recording needs a fresh approved run.
- **Session 11:** `repo.save_replay` is an upsert, so calling it to change one field inserts a row
  of nulls and fails on the not-null columns -- which is what `hide` did the first time it was ever
  run. `set_replay_published` is now a plain UPDATE, but the same trap is open for any future
  partial write through `save_replay`.

- **Session 10, part 2:** the suite has **never been run against the lab**. Eight of the nine
  scenarios inject flags that §16 lists as present in our trimmed lab, but only `paymentFailure`
  has ever been seen to trip an alert end to end. The others may not reach the error-rate or
  latency thresholds at all, in which case the runner reports "no alert within Ns" and the
  scenario needs its flag, threshold or timeout changed. Expect the first real run to be a
  scenario-debugging session, not a measurement.
- **Session 10, part 2:** the comparison run is **quota-bound, not code-bound**. One baseline run
  spent 95 of 102 seconds in rate-limit backoff, and a full `--variant both` sweep is roughly 300
  model requests against a limit of 100/day/model. Either the suite runs a few scenarios a day,
  or it runs from cassettes (which is what they are for), or the project pays for a tier. This is
  a decision to make before part 2, because it changes what the report can claim.
- **Session 10 or 11:** `GRAPH_VARIANT` is read per process, not per run, so comparing
  architectures means recreating the firebreak container between phases (~40s, handled by the
  runner). The `variant` column already exists on `runs`; letting intake take the variant from the
  alert or from a queue message would make an interleaved comparison possible and remove the
  restart.
- **Session 11:** cassette keys fold absolute instants in time-like arguments to `<instant>` but
  leave everything else alone, so two runs that ask for different *relative* windows
  (`now-15m` vs `now-30m`) are correctly different keys, while two runs asking the same question
  at different wall-clock times share one. Untested against a tool whose arguments carry a
  timestamp under a name not in `_TIME_KEYS`.

- **Session 11 or 12:** the Knowledge agent's citations do not survive the citation guard. On
  the one real run in the system, all four of its findings carry an empty `citations` list and a
  populated `uncited` list -- `[service-catalog.yaml#payment]`, `[runbooks/high-error-rate.md#
  Confirm it is real]` and two more. Either the agent is inventing section anchors, or the guard
  cannot match the form it writes to the form retrieval returns. Until that is known, every
  Knowledge finding is unsourced by the system's own test, which is also why the new
  `uncited_claim` detector fires four times on a run that looks fine.
- **Session 11:** the postmortem judge has **no human labels**, so its grades are uncalibrated and
  must not be quoted. `evals/judge/labels.example.yaml` is the form to copy; about twenty drafts
  is enough to see bias. Worth doing before the judge is used to compare architectures, because
  an uncalibrated judge comparing two systems measures the judge.
- **Session 11:** the judge's score for INC-16 moved from 4.0 to 5.0 when the record it grades
  against was widened from 6,000 to 20,000 characters. The change was principled -- a partial
  record makes `evidence_bound` unanswerable -- but it is exactly what tuning-to-taste looks like
  from the outside, and the human labels are the only thing that can distinguish them.

## Session Log
_(newest at the bottom; format below)_

<!--
### Session N: <title>, YYYY-MM-DD
- Done: ...
- Files: ...
- How to run / see it: ...
- Left half-done: ...
- Next: ...
-->

### Session 0: Repo restructure, 2026-12-21
- Done: `origin` now points at the `firebreak` repo (nothing pushed). Sevline moved to
  `apps/sevline-web`, `apps/sevline-api` and `packages/shared`. Workspaces, lockfile, scripts,
  ESLint and the API's path to the built web app updated. CI is manual-only. Added folder READMEs,
  the Makefile and a work-in-progress README. Renamed `claude.md` to `CLAUDE.md`.
- Files: root config files, `apps/sevline-api/src/app.js`, `.github/workflows/ci.yml`, `Makefile`,
  `README.md`, `docs/*`.
- How to run / see it: `docker compose up -d mongo`, `make seed`, `make dev`, then open
  http://localhost:5173 and sign in as `priya@sevline.dev` / `sevline-demo`.
- Checked: lint and build pass; sign-in, incident list, stats and the 401 work through the Vite
  proxy; production mode serves the built web app. No dependency versions changed.
- Left half-done: nothing. Package names are still `@sevline/client` and `@sevline/server`.
- Next: Session 1.

### Session 1: Infrastructure, 2026-12-21
- Done: compose stack (Mongo replica set, Postgres with pgvector, Redis, Caddy, Sevline, Firebreak
  stub), dev mode with hot reload, OTel Demo 3.2.0 behind the `lab` profile, alert rules,
  Alertmanager, `make flag` for faults.
- Files: `infra/`, `apps/firebreak/`, `apps/sevline-*/Dockerfile`, `Makefile`.
- How to run / see it: `make up`, open http://localhost. For the lab: `make lab`, wait a few minutes,
  `make flag KEY=paymentFailure VALUE=100%`, then `make logs S=firebreak`. Shop: localhost:8080,
  Prometheus: localhost:9090, Jaeger: localhost:16686/jaeger/ui.
- Checked: `paymentFailure` on at 15:56:39 UTC; `ServiceHighErrorRate` for `payment` (100%) reached
  Firebreak at 15:59:46 and resolved at 16:02:46 after the flag was turned off. Mongo transactions
  commit and roll back. Sevline works with Firebreak stopped. Hot reload works for all three apps.
  A cold `make lab` takes about 5 minutes on this Mac.
- Left half-done: `/agent/*` is refused until Session 2 adds `/api/auth/check` (intended).
  `/health` on Firebreak is liveness only until it uses its databases (Session 6).
- Data: the old Sevline demo database was deleted at the owner's request.
- Next: Session 2.

### Session 2: Sevline API for agents, 2026-12-22
- Done: the whole machine-facing half of Sevline. Capability table with the `agent` role in
  `@sevline/shared`; `ServiceToken` with bearer auth and a token script; `/api/auth/check` (so
  Caddy's `forward_auth` on `/agent/*` now passes signed-in users through); `withTransaction` so
  every change writes its timeline event and webhook row atomically; idempotent incident create on
  `alertFingerprint` (unique partial index) and idempotent findings and action proposals;
  `ActionRequest` with its state machine and CAS on the decision; ten new timeline event types;
  the transactional outbox and its HMAC-signing delivery worker with backoff and jitter; SSE
  `/api/incidents/:id/events` with `Last-Event-ID` catch-up. Added a stub
  `POST /webhooks/sevline` to Firebreak that verifies the signature and dedupes, so the loop is
  demonstrable now (Session 8 makes it resume the graph).
- Files: `packages/shared/src/{roles,action,schemas,index}.js`;
  `apps/sevline-api/src/{models/{ServiceToken,ActionRequest,WebhookDelivery,Incident,TimelineEvent,Counter}.js,
  lib/{transaction,incidentEvents,sse}.js, middleware/{auth,rateLimits}.js,
  services/{incidentService,actionService,outbox,webhookWorker}.js,
  controllers/{incidentController,authController,streamController}.js,
  routes/{incidentRoutes,authRoutes}.js, config/env.js, index.js, app.js}`;
  `apps/sevline-api/scripts/create-service-token.js`;
  `apps/firebreak/src/firebreak/api/webhooks.py`; `apps/sevline-web/src/components/Timeline.jsx`;
  `infra/{docker-compose.yml,.env.example,caddy/Caddyfile}`; `Makefile`;
  `apps/sevline-api/.env.example`.
- How to run / see it: `make up`, then `make token` and paste the printed value into
  `SEVLINE_SERVICE_TOKEN` in `infra/.env`. Sign in at http://localhost as
  `priya@sevline.dev` / `sevline-demo`. Agent calls:
  `curl -H "Authorization: Bearer <token>" -H 'content-type: application/json' -X POST
  localhost/api/incidents -d '{...,"source":"firebreak","alertFingerprint":"x"}'`.
  Live timeline: `curl -N -b cookies.txt localhost/api/incidents/<id>/events`.
  Webhooks arriving: `make logs S=firebreak`.
- Checked (against the real compose stack, with transactions on and no fallback warning):
  three parallel creates with one fingerprint → `201 200 200`, one incident; the same `findingId`
  and the same `idempotencyKey` posted twice → one row, `created:false` the second time; the agent
  token gets `FORBIDDEN` on `/transitions`, `/commander`, `/postmortem` and `/decision`; rejecting
  without a reason is a 400; a stale version is a 409; two parallel approvals → one 200, one 409,
  exactly one `action_approved` event; `verified → executing` is refused as
  `INVALID_ACTION_TRANSITION`; draft written, accept refused before `resolved`, accepted after,
  then the SEV2 closes; writes to a closed incident are refused. Webhooks: `action.approved`
  delivered and HMAC-verified by Firebreak; with Firebreak stopped a rejection still returns 200
  and the delivery retried to `attempts=5` before draining on restart; a bad signature is 401, a
  400s-old timestamp is 400, a repeated delivery id is ignored. SSE: live note, commander and
  finding events, plus `Last-Event-ID` replaying exactly the two missed events.
  `/agent/*` is 401 anonymous and reaches Firebreak with a session.
- Left half-done: nothing in this session's list. Firebreak's webhook handler only logs (Session 8),
  and the client still polls (Session 4). Ruff could not be run locally (no `uv` on this machine);
  the Python file was checked by running it in the container.
- Next: Session 3 (UI redesign foundations). Read `docs/DESIGN.md` first.

### Session 3: UI redesign, foundations, 2026-12-22
- **Done:** the token layer in `index.css` (navy canvas, cream ink, coral reserved for the one
  thing that needs a decision), light tokens as a full inversion, 13 primitives in `src/ui/` on
  Radix, the app shell with a ⌘K palette and a shortcuts dialog, route-level code splitting with an
  enforced gzip budget, a rewritten seed built on the real OTel Demo services, the redesigned
  sign-in/register pages and incident list, and the landing page at `/`.
- **Files:** `apps/sevline-web/src/index.css`, `src/ui/*` (13), `src/shell/*` (5),
  `src/pages/landing/*` (12), `src/pages/{LandingPage,IncidentsPage,AuthShell,LoginPage,RegisterPage}.jsx`,
  `src/components/{incidents,auth}/*`, `src/components/RouteFallback.jsx`, `src/App.jsx`,
  `src/main.jsx`, `scripts/check-bundle-size.mjs`, `apps/sevline-api/scripts/seed.js`.
- **Run it:** `npm run dev --workspace @sevline/client`, then `http://localhost:5173/`. The landing
  page only shows at `/` when signed out — signed in, `/` redirects to `/incidents`.
- **Checks:** `npx eslint .` clean; `npm run build:size` passes (entry 138.7 KB of 200 KB, largest
  route 54.2 KB); every one of the 97 source modules served by Vite without a transform error; the
  landing page, both auth pages and the incident list server-rendered without throwing.
- **Fixed on the way:** `Button asChild` threw, because the loading spinner was rendered beside
  `children` and Radix `Slot` takes exactly one child. Wrapped in `Slottable`. It was only caught
  because two agents hit it independently and worked around it instead of reporting it as done.
- **Half-done:** nothing, but see the open issues: the diagram's layout has not been looked at in a
  browser, and light mode has not been tuned.

### Session 4: UI redesign, incident page, 2026-12-22
- **Done:** `useIncidentStream` (SSE written into the TanStack Query cache, deduped, version-guarded,
  with a `connecting | live | offline` status driving the polling fallback); a recorded agent-run
  fixture and `useAgentRun` replaying it on the real event contract; the rebuilt timeline with
  human/agent filtering and structured finding payloads; the investigation panel (plan, parallel
  fan-out with a concurrency strip, collapsible tool calls, six result shapes, ranked hypotheses,
  cost meter); the approval card with a tier-2 confirmation, a required reject reason and 409
  recovery; the postmortem editor with accept-draft and a per-field diff; and the composed incident
  page.
- **Files:** `apps/sevline-web/src/api/{useIncidentStream,useAgentRun,actions,postmortem}.js`,
  `src/fixtures/agentRun.js`, `src/components/{agent,approval,timeline,postmortem,incident}/*`,
  `src/components/{Timeline,PostmortemForm,ActionsPanel,StatusStrip,IncidentFields}.jsx`,
  `src/pages/{IncidentPage,NewIncidentPage}.jsx`; on the API side
  `src/services/incidentService.js` and `src/models/{Incident,TimelineEvent}.js`.
- **Run it:** `make dev` (or the API plus `npm run dev --workspace @sevline/client`), sign in as
  `priya@sevline.dev` / `sevline-demo`, and open **INC-3** — it is the awaiting-approval incident
  with five findings and a tier-2 proposal. INC-5 is the escalated one, INC-1 the closed SEV1 with a
  full run, INC-2 has an unaccepted draft.
- **Checks:** all six seeded incidents server-rendered against the live API; the approval buttons
  appear for `priya` (responder) and not for `sam` (reporter), from the capability table rather than
  a role string; the accept-draft flow verified end to end against the running API.
- **Design correction (important):** `acceptPostmortemDraft` used to copy the draft straight into
  `incident.postmortem`, which meant one click satisfied the SEV1/SEV2 close rule with text no human
  had read — the opposite of what the project promises. It now records `acceptedBy`/`acceptedAt`,
  writes a `postmortem_draft_accepted` event, and leaves `postmortem` empty; the editor is filled
  from the draft and the responder must Save. Verified: after accepting, closing still returns
  `POSTMORTEM_REQUIRED`, and only a human `PUT /postmortem` clears it.
- **Half-done:** nothing. The compatibility utilities (`field`, `label`, `btn*`) added in Session 3
  have been removed now that every page uses the real primitives.
- **Next:** Session 5 (MCP servers).

### Session 5 (part 1 of 5): mcp-prometheus, 2026-12-23
- **Scope:** by the owner's decision, Session 5's five MCP servers are built and reviewed one at a
  time. This entry covers `mcp-prometheus` only; the session stays 🟡.
- **Done:** the first tool server. Four read-only tools (`query`, `query_range`, `list_metrics`,
  `alerts`) on streamable HTTP at `:9001/mcp`, with `GET /health` beside them. A GET-only
  Prometheus client over a fixed table of five `/api/v1/*` paths. A summariser that replaces each
  series with its shape (min/max/avg/first/last, `peak_at`, `direction`, evenly spaced samples),
  sorts by peak before capping, and reports every cap in `truncated` and `note`. A time parser
  accepting `now-15m`. Pydantic result models, so the model is told the output schema before it
  calls. An explicit Host allowlist, because the SDK only auto-enables DNS-rebinding protection on
  localhost. Compose service, healthcheck, `firebreak` depends on it, and `make mcp-smoke`.
- **Files:** `mcp/prometheus/{pyproject.toml,uv.lock,Dockerfile,.dockerignore,README.md}`,
  `mcp/prometheus/src/mcp_prometheus/{__init__,__main__,config,timeparse,prom,models,summarize,server}.py`,
  `mcp/scripts/smoke.py`, `infra/docker-compose.yml`, `Makefile`, `docs/{PROJECT,EXPLAINERS}.md`.
- **Run it:** `make lab`, wait for the warm-up alerts to clear, then `make mcp-smoke S=prometheus`.
  `curl localhost:9001/health` works without the lab. Inject with
  `make flag KEY=paymentFailure VALUE=100%` and re-run the smoke; `make flag KEY=paymentFailure VALUE=off`
  afterwards. `make down` when finished — the lab makes this Mac slow.
- **Checked against the live lab:** all four tools answered; seven smoke calls, nought unexpected.
  With `paymentFailure=100%` the `alerts` tool returned payment at 100% and checkout at 62.5%
  (the fault and its blast radius), and `query_range` on the error-ratio rule put payment first with
  `direction: "rising"`, `peak_at` at 14:04 for a flag set at 14:02. Capping proven: 14 series
  requested at `max_series=4` returned `series_total: 14, truncated: true` with a note naming the
  count. Bad PromQL came back as `isError=True` carrying Prometheus's own parse error; a backwards
  window was refused before any HTTP. With Prometheus stopped, `/health` stayed 200 with
  `prometheus_reachable: false` and every tool returned a clear "the lab may not be running" error —
  so `make up` without `--profile lab` still reaches healthy. Ruff clean.
- **Interop proven, not assumed:** the smoke client runs mcp **1.30.0** against the **2.4.1** server
  and negotiates protocol `2025-11-25`. That is the version split Session 6 needs.
- **Measured:** `query_range` on `traces_span_metrics_calls_total` over 30 minutes at a 15s step is
  148,609 characters raw (125 series) and 10,973 through this server — and bounded, where raw grows
  with series x points.
- **Left half-done:** nothing in this server. The other four servers are the rest of Session 5.
- **Next:** `mcp-jaeger`, after the owner has read and tested this one.

### Session 5 (parts 2-5 of 5): the remaining four MCP servers, 2026-12-23
- **How it was run:** the owner asked for the other four servers to be built in parallel. Four
  agents each owned exactly one `mcp/<name>/` directory and were forbidden the shared files;
  compose wiring, `mcp/scripts/smoke.py`, the docs and the commits were done here afterwards, so no
  two writers ever touched the same file. Each was briefed with API facts verified against the live
  lab first, so none of them had to guess at an upstream.
- **Done:** `mcp-jaeger` (`search_traces`, `get_trace`, `service_dependencies`, `list_services`),
  `mcp-opensearch` (`search_logs`, `log_services`, `log_volume`), `mcp-changes` (`recent_changes`,
  `flag_state`, `flag_history`, plus the flagd watcher that creates the history they serve) and
  `mcp-sevline` (eight tools, the agent's write path into the record). All five are in compose with
  healthchecks, published on `127.0.0.1` only, and `firebreak` now waits on all five.
- **Files:** `mcp/{jaeger,opensearch,changes,sevline}/**` (each: `pyproject.toml`, `uv.lock`,
  `Dockerfile`, `.dockerignore`, `README.md`, `src/mcp_<name>/*.py`), `mcp/scripts/smoke.py`,
  `infra/docker-compose.yml`, `Makefile`, `docs/{PROGRESS,PROJECT,EXPLAINERS}.md`, and fixes to
  `mcp/prometheus/src/mcp_prometheus/{prom,server}.py`.
- **Run it:** `make lab`, then `make mcp-smoke` for all five, or `make mcp-smoke S=jaeger` for one.
  Health: `curl localhost:900{1,2,3,4,5}/health`. `mcp-sevline` needs
  `SEVLINE_SERVICE_TOKEN` in `infra/.env` (`make token ARGS="--name mcp-sevline"`) — a token was
  issued and stored this session. **Do not `make seed` afterwards: it calls `dropDatabase()` and
  deletes the service token.**
- **Checked, after the agents finished and the machine was quiet:** `make mcp-smoke` = **41 calls
  across 5 servers, 0 unexpected**, every server reporting `protocol: 2025-11-25` from an mcp 1.30.0
  client against a 2.4.1 server. Exactly two deliberate failures per server, all ten arriving as
  readable tool errors. Idempotency of the Sevline writes proven by running the block twice: 7
  incidents before, 7 after. `mcp-sevline`'s capability guard proven by adding a forbidden route in
  the running container — `RuntimeError: routes outside the Sevline 'agent' role:
  {'close_incident': 'incident:transition'}`. `change_log` holds its 22 `flag_baseline` rows and
  nothing from testing. Ruff clean on all five.
- **Condensing, measured on live data:** `search_traces` on 20 checkout traces 1,921,308 -> 3,764
  bytes (0.20%); a 194-span trace 199,510 -> 9,555 (4.8%); `search_logs` 133,324 -> 4,698 (28x, with
  50 scanned lines collapsing to 9 distinct messages); `recent_changes` 14,989 -> 542 once baselines
  were excluded; `get_incident` on INC-1 8,510 -> 3,197.
- **Upstream facts worth keeping:** Jaeger 2.23.0 has **no v1 trace API** (`/api/traces` is 404),
  serves only v3 under `/jaeger/ui` with `query.`-prefixed parameters and an NDJSON streaming body,
  and **silently ignores `query.attributes[...]`** (a real filter and a nonsense one returned
  byte-identical 304,988-byte bodies), so `errors_only` is filtered server-side. `/api/dependencies`
  is the one surviving v1-shaped endpoint. The log index holds **eight spellings of three severity
  levels** and 2,708 of 14,695 documents (every frontend-proxy access log) have no severity at all,
  so level filtering goes through the OTel `severity.number` floor. flagd rewrites its file in
  place, so the watcher polls rather than watching the inode.
- **Fixed here, not by an agent:** `mcp-prometheus`'s `/health` made an upstream request, which is
  what flipped it to `unhealthy` under load while it was serving fine; it now reports what the last
  real tool call saw and probes only on `?probe=1`. `mcp-sevline`'s health probe could block for 20s
  against a 15s healthcheck budget and now has its own 2s leash. Compose's MCP healthchecks moved to
  a patient `x-mcp-timing` anchor.
- **Left half-done:** nothing in Session 5's list. See the open issues above, especially that
  `get_trace`'s success path and `mcp-sevline`'s incident references are not covered by the smoke
  runner because it cannot chain ids.
- **Next:** Session 6 (Firebreak core graph). It is the first session that writes agent code rather
  than tool surfaces, and it consumes these five servers through `langchain-mcp-adapters`.

### Session 6: Firebreak core graph, 2026-12-24
- **Built:** the whole investigation path, from an Alertmanager webhook to a ranked hypothesis and a
  proposed action sitting on a Sevline incident, waiting for a human.
  - **Storage.** Six tables (`runs`, `run_alerts`, `findings`, `run_events`, `cost_events`,
    `outbox`) under Alembic, plus `db/pool.py` (one psycopg pool) and `db/repo.py` (every SQL
    statement in the service, nowhere else). The one piece of real cleverness is a *partial* unique
    index, `uq_runs_open_group_key`, over `group_key` where `status` is open: Postgres then refuses
    a second open run for one outage, so `claim_run_for_group` is an `INSERT ... ON CONFLICT DO
    NOTHING RETURNING` and the loser simply reads the winner's row. No application lock.
  - **Intake.** A Redis Stream consumer group (`XREADGROUP`, `XACK`, and `XAUTOCLAIM` for messages
    a dead worker left pending). Alerts inside a 10-minute window on one group key join one run and
    one Sevline incident. It **acks only after the run row exists**, so a crash mid-handling
    redelivers rather than loses.
  - **Agents.** A Commander and three specialists (metrics, change, tracelog), each on an
    allow-listed subset of the MCP servers; `AGENT_SERVERS` gives **no agent `mcp-sevline`**, so no
    agent can write anywhere. Every tool result comes back wrapped in
    `<untrusted-tool-output ...>` and the system prompt says so. Three guards drop invented
    citations: a hypothesis citing a finding that does not exist, an `evidenceRefs` entry that does
    not exist, and a finding citing a tool call that was never made (recorded as
    `data.uncitedToolCalls` rather than silently dropped). All three fired in testing.
  - **Graph.** LangGraph `StateGraph` on a Postgres checkpointer, fanning out to the specialists
    with `Send` and merging with `operator.add` reducers. Runtime objects (clients, meter) travel in
    `context_schema`, not state, so they are never checkpointed. `sweep()` resumes interrupted runs
    at startup — proven: after one rebuild three runs came back from their checkpoints.
  - **Delivery.** A transactional outbox, drained by a worker that keeps per-run ordering by
    blocking a run's queue on failure, retries only what is retryable, and parks the rest as `dead`.
    Findings and notes reach Sevline through the `agent` role only.
  - **Stream.** `run_events` rows carry a Postgres-assigned `seq` which *is* the SSE event id, so
    `Last-Event-ID` catch-up is exact. `follow()` subscribes to Redis before reading the backlog and
    drops duplicates by `seq`, so nothing is missed in the gap between the two.
  - **Web.** `useAgentRun` now takes a snapshot then follows the real stream. The fixture is
    unwired, kept for Session 11.
- **Files touched:** `apps/firebreak/` (new `db/`, `intake/`, `agents/`, `graph/`, `tools/`,
  `events/`, `outbox/`, `telemetry/`, `api/`, `migrations/`, rewritten `main.py`, `config.py`),
  `apps/sevline-web/src/api/useAgentRun.js`, `.../components/agent/InvestigationPanel.jsx`,
  `.../fixtures/agentRun.js`, `infra/docker-compose*.yml`, `infra/.env.example`, `infra/send_alert.py`,
  `Makefile`, `eslint.config.js`, `.prettierignore`, `docs/EXPLAINERS.md`, `docs/PROJECT.md`.
- **Pinned this session:** langgraph 1.3.6, langgraph-checkpoint 4.4.2, langgraph-checkpoint-postgres
  3.3.0, langchain-core 1.9.6, langchain-groq 1.2.1, langchain-mcp-adapters 0.3.2, **mcp 1.30.0**
  (the adapters pin the v1 client while the five servers run the 2.4.1 v2 server — a deliberate
  split), psycopg 3.3.11, psycopg-pool 3.3.4, redis 8.2.1, sqlalchemy 2.1.10, alembic 1.20.1,
  opentelemetry-sdk/exporter 1.44.0 (1.41.0 would not resolve against fastapi 0.168.4).
- **How to run it:**
  ```
  make lab                     # the OTel Demo, Prometheus, Jaeger, OpenSearch
  make up                      # Sevline, the five MCP servers, Firebreak
  curl -s localhost:8000/health | python3 -m json.tool
  make flag KEY=cartFailure VALUE=100%      # inject a fault, then wait for the alert
  make runs                                  # or watch the incident page in Sevline
  ```
  A run takes two to three minutes and costs about a cent.
- **End-to-end result — three fault types, all diagnosed correctly:**

  | fault | alert fired on | agents concluded | proposed |
  |---|---|---|---|
  | `cartFailure=100%` | `ServiceHighErrorRate` **cart** | the flag, 0.85 confidence | `disable_flag(cartFailure)` tier 2 |
  | `paymentUnreachable=on` | `ServiceHighErrorRate` **checkout** | the flag, in **payment** | `disable_flag(paymentUnreachable)` tier 2 |
  | `productCatalogLockContention=on` | `ServiceHighLatency` **product-catalog** | the flag, p95 150 ms → 15 s | `disable_flag(productCatalogLockContention)` tier 2 |

  The middle row is the one worth noting: the alert named checkout and the fault was in payment, and
  the agents attributed it correctly rather than to the service the alert pointed at. They also
  produced *negative* findings ("no checkout changes in the 30 minutes before the spike") to rule out
  a deploy, which is the shape a human on-caller would want. Fault 3 ran with the tracelog specialist
  failed on quota and still reached the right answer from metrics and change alone.
- **Also verified:** migration up/down/up; every `repo.py` statement against real Postgres; the
  `mcp-sevline` capability guard refusing a route outside the `agent` role when one is added; all
  five structured-output schemas strict-safe; SSE replay by `Last-Event-ID` and by `?after=`, both
  direct and through Caddy (401 anonymous, 200 with a session); `firebreak.run` and
  `firebreak.agent.*` spans in Jaeger carrying `gen_ai.*` attributes; outbox 78 delivered, 0 dead;
  ESLint and Prettier clean; the client build at 138.8 KB of its 200 KB budget.
- **Left half-done / not verified:**
  - **The panel was never looked at.** Its data path is verified request by request, but no browser
    was available, so its rendering of real data is unchecked. Same gap as Session 4.
  - LangSmith is wiring only — no key was set, so no trace was ever sent there.
  - `infra/.env` has `SPECIALIST_MODEL=openai/gpt-oss-120b` as a temporary override; see the quota
    issue above for why, and revert it once the day rolls over.
  - Four outbox rows sit `pending` for runs that never got an incident (they predate the
    `attach_incident` fix). Harmless, but they will not drain.
- **Next:** Session 7 (remaining specialists + RAG). The TraceLog agent already exists from this
  session, so Session 7 is mostly the runbooks, `service-catalog.yaml`, and the RAG path.

### Session 7: Remaining specialists + RAG, 2026-12-24
- **Built:** the knowledge half of the system -- a corpus, a retrieval pipeline, an agent that uses
  it, and an eval that says whether any of it works.
  - **Corpus.** `knowledge/service-catalog.yaml` (13 services) and 13 runbooks. The facts in them
    are derived, not remembered: `depends_on` comes from the demo's own `*_ADDR` wiring in
    `compose.yaml`, thresholds from `infra/prometheus/rules/services.yml`, and the fault list from
    `demo.flagd.json`. They are written around what actually distinguishes each service -- "checkout
    has no fault flag of its own", "payment stays silent when it is unreachable" -- because that is
    the knowledge worth retrieving rather than re-deriving.
  - **Storage.** `knowledge_chunks` carries the same text three ways: `body` for the agent, a
    generated `tsvector` for exact tokens, and `vector(384)` for meaning, with a GIN index and an
    HNSW cosine index.
  - **Chunking.** Split at headings; short sections merge into a neighbour; each chunk is embedded
    with a contextual header (`runbook / payment / payment runbook > Fix`) that is indexed and never
    stored. See explainer 38.
  - **Retrieval.** Lexical and dense in parallel, fused with RRF, context-weighted by dependency
    graph and postmortem recency, then reranked by a cross-encoder. See explainer 39.
  - **Knowledge agent.** Query, judge, report -- three model calls, at most two searches, one
    reformulation. Citations are checked against what was actually retrieved. See explainer 41.
  - **Eval.** 41 labelled queries in five groups, scored across five configurations. See explainer 40.
- **Files touched:** new `knowledge/` (14 files), new `apps/firebreak/src/firebreak/rag/`
  (chunk, embed, store, ingest, retrieve, graph, `__main__`), new `agents/knowledge.py`, new
  `evals/retrieval/`, plus `db/models.py`, `migrations/`, `agents/{prompts,schemas}.py`,
  `graph/{nodes,runner}.py`, `api/health.py`, `main.py`, `config.py`, `tools/mcp.py`,
  `Dockerfile`, `pyproject.toml`, `infra/docker-compose{,.dev}.yml`, `Makefile`.
- **Pinned this session:** fastembed 0.10.0, pgvector 0.4.2, pyyaml 6.0.3. Models:
  `BAAI/bge-small-en-v1.5` (384-dim) and `Xenova/ms-marco-MiniLM-L-6-v2`, both ONNX, baked into the
  image, no torch.
- **How to run it:**
  ```
  make up
  curl -s localhost:8000/health | python3 -m json.tool   # corpus: 64 chunks, 64 embedded
  make rag-search Q="checkout is failing but payment looks fine" S=checkout
  make rag-eval                                          # recall@5 and MRR per configuration
  make rag-ingest                                        # after editing a runbook
  ```
- **Retrieval eval result** (41 queries, k=5; per-group columns are MRR):

  | config | recall@5 | MRR | catalog | lexical | procedure | reasoning | semantic |
  |---|---|---|---|---|---|---|---|
  | lexical | 0.512 | 0.488 | 0.688 | 0.850 | 0.167 | 0.714 | **0.000** |
  | dense | 0.976 | 0.897 | 1.000 | 1.000 | 0.694 | 0.929 | 0.811 |
  | hybrid | 0.976 | 0.873 | 1.000 | 0.950 | 0.694 | 0.857 | 0.811 |
  | dense+rerank | **1.000** | **0.915** | 1.000 | 0.950 | 0.917 | 1.000 | 0.753 |
  | full | **1.000** | **0.915** | 1.000 | 0.950 | 0.917 | 1.000 | 0.753 |

  Two findings worth stating plainly, both against the spec's assumptions. **Hybrid fusion scores
  worse than dense alone** on MRR, and **`dense+rerank` is identical to the full pipeline** on every
  metric and every group -- so the lexical arm contributes nothing here. It stays, for reasons in
  the decision log, but as a hedge rather than a contributor. The reranker does earn its place:
  `procedure` goes 0.694 -> 0.917 and `reasoning` 0.857 -> 1.000, though `semantic` drops
  0.811 -> 0.753.
- **Knowledge agent, live:** on a checkout incident it returned four findings in 3 calls / 11.7 s /
  $0.0024, the strongest being "checkout has no fault flag of its own; errors stem from
  dependencies" at 0.95 confidence, citing `runbooks/checkout.md`. On a TLS-certificate incident the
  corpus knows nothing about, it searched twice and returned **zero findings** with the reason --
  which is the behaviour that matters, since a fluent summary of an empty retrieval would be weighed
  as evidence by the Commander.
- **Also verified:** migration up/down/up with `change_log` intact; corpus ingest idempotent (pass 2
  writes nothing) and able to recover vectors after an embedding failure; models load offline;
  dependency expansion resolves both directions; RRF ranks a both-arms hit above a single-arm rank-1
  hit; recency half-life 90 days; `/health` reports the corpus; all new schemas strict-safe; full
  Python and ESLint lint clean.
- **Bugs found and fixed while building** (all by running it, not by reading it):
  - **Alembic autogenerate proposed dropping `change_log`**, mcp-changes's table in the shared
    database -- the change history the Change specialist reads. `include_object` now excludes
    foreign tables *and their indexes*.
  - **The corpus could never recover its vectors.** Both layers of the idempotency check compared
    content hashes alone, so rows written by the no-model fallback were "current" forever. A
    degradation path that cannot recover is worse than none.
  - **`<=>` has no implicit cast.** A Python list adapts to `double precision[]`, which Postgres
    coerces on assignment into a vector column -- so writing worked and querying failed. Fixed with
    an explicit `::vector`.
  - **The recency boost was dead code**: `Hit` had no `doc_date`, so the branch read a missing
    attribute through `getattr` and always returned 1.0.
  - **Chunk labels misdescribed their bodies.** A forward-merged chunk was labelled with only the
    first heading, so payment's "Fix" content sat in a chunk labelled "Confirm" -- and that label is
    embedded, so it was a wrong contextual header, not a cosmetic one. Trailing short sections were
    also emitted as their own tiny chunks instead of merging backwards.
  - Two signature guesses of mine (`call_structured`, `ReportedFinding.evidence`) were simply wrong
    and cost a live run; the specialist-failure containment from Session 6 caught both.
- **Left half-done / not verified:**
  - **Still no browser**, so the panel has not been seen rendering the knowledge specialist's step
    or findings. The event shapes match what the other specialists emit, which is as far as this can
    be checked without one.
  - The recency boost has nothing to act on until postmortems sync (Session 9).
  - `infra/.env` still carries `SPECIALIST_MODEL=openai/gpt-oss-120b` from Session 6. Quota reset
    today, so it can go back to `gpt-oss-20b` whenever.
- **Next:** Session 8 (HITL + remediation over A2A). It is the first session where an agent's
  proposal can actually change the target system, so the approval path and the action catalog's
  policy check are the whole of it.

### Session 7.5: UI pass on the incident page, 2026-12-24
Not a planned session: requested after the first visual review of Sessions 4/6/7 together, which
was also the first time anyone had actually looked at the incident page with real agent output in
it. Three complaints -- unreadable timestamps everywhere, a Timeline tab that "looks very weird",
and a poor expanded step in the Investigation tab -- plus "think like a user trying to find the
issue".

**What was done**
- **Timestamps.** New `ui/Time.jsx` (`Time`, `RichText`) and new helpers in `lib/format.js`
  (`formatElapsed`, `formatClock`, `formatClockSeconds`, `formatDayLabel`, `dayKey`, `timeTooltip`,
  `isoMatcher`). Applied to the header, the timeline, finding cards, hypotheses, table cells and
  the incident description. Stored values are untouched.
- **`formatDuration` carry bug.** `Math.round(59.6)` produced `10h 60m`; it now carries, including
  23h 59.8m into `1d`. This was on screen in the Timeline tab.
- **Timeline tab.** The headline of a finding row is now the finding's own title -- it was
  "change reported a finding", repeated seven times with the raw agent key, while the actual claim
  sat in a card below. Day separators added; rows show clock time with relative + UTC in the
  tooltip. `FindingBody` no longer repeats the title and closes with a provenance footer
  (agent · kind · confidence) instead of opening with one. Citations are labelled "Sources".
- **Investigation tab.** New `Verdict` card: most likely cause, confidence, "Because" (the cited
  findings by *title*, click to jump), and the proposed fix with tier, rationale, blast radius and
  undo plan. The panel is adaptive -- plan-and-trace while live, verdict-first once settled, with
  the whole trace folded into a new `ui/Disclosure.jsx`. Auto-scroll and the height cap are
  disabled when settled, or the verdict scrolls off the top.
- **Evidence chips** render the finding's title, not `f-change-flag-turned-on`. The component
  already had the title and was using it only for the tooltip.
- **Finding cards** lead with the claim; agent, kind and confidence moved to a footer; the raw id
  is a tooltip rather than a visible line. One `kindLabel` now shared by both tabs, which had been
  disagreeing ("Evidence" vs "evidence") on the same finding.
- **Table tool results** carry up to 5 rows (`shape.py`: `MAX_ROWS`, `MAX_CELL_CHARS`, `_cell`) and
  render as a real table with a truncation line. Old runs fall back to the chips view.
- **Metric previews** no longer use scientific notation below 1e9: a p95 of 15000 ms was rendering
  as `1.50e+4`.
- **Empty approval block** removed: it announced a non-event above the incident description and
  contradicted the investigation panel.
- **Specialist prompt** now requires full ISO-8601 instants so future prose is convertible.

**A correction worth recording.** The `WALL CLOCK 618m 57s` in the review screenshots was not a
bug: a `UPDATE runs SET finished_at = now()` I ran during Session 7 cleanup stamped 7 of 33 runs
with a single identical finish time, ~10h after they started. Repaired from each run's last event
(`finished_at = max(run_events.at)` where the gap exceeded two minutes); INC-13 now reads 7m 44s.
The code was always correct.

**Files touched:** `apps/sevline-web/src/ui/{Time,Disclosure,index}.{jsx,js}`,
`src/lib/format.js`, `src/pages/IncidentPage.jsx`, `src/components/Timeline.jsx`,
`src/components/timeline/{TimelineEntry,FindingBody}.jsx`,
`src/components/incident/IncidentHeader.jsx`, `src/components/approval/ApprovalList.jsx`,
`src/components/agent/{Verdict,InvestigationPanel,Findings,Hypotheses,ResultPreview,agentMeta}.{jsx,js}`,
`apps/firebreak/src/firebreak/tools/shape.py`, `apps/firebreak/src/firebreak/agents/prompts.py`.

**How to see it:** `make up`, open `http://localhost`, sign in as `priya@sevline.dev` /
`sevline-demo`, open INC-13. Investigation tab leads with the verdict; Timeline tab has day
separators and finding-led rows. `make down` to stop.

**Verified:** ESLint and ruff clean; client build 22.7 KB gzipped for the incident chunk (budget
200 KB initial); format helpers unit-checked including the carry cases; shaper checked against a
real alerts payload; the table renderer checked against a temporary row-bearing event which was
then deleted (confirmed 0 remaining). Screenshots taken through headless Chrome, since the browser
extension is not connected.

**Left undone:** no new agent run was triggered to see rows arrive through the live path -- the
commander model had 7 requests left on the day's quota against ~15-21 needed for a run, and a
half-finished run would have proved nothing. The shaper and the renderer were each verified
directly instead. Old prose keeps its bare `21:42 UTC` times by design.

### Session 8: HITL + remediation (A2A), 2026-12-24
- Done: the whole human-in-the-loop path, end to end.
  - **`remediation/`**: a new service, the only process allowed to change the target system.
    A2A server on 8100 (agent card at `/.well-known/agent-card.json`, four skills:
    `dry_run_action`, `execute_action`, `verify_action`, `undo_action`), `policy.yaml` as the
    action catalog, two write paths (the flagd file read-write, the Docker socket), an
    independent approval check against Sevline with its **own** service token, its own
    `change_log` row, a PromQL verification loop, and an undo it performs itself on failure.
    The gate is ordered and stops at the first failure: policy, rate, approval, precondition,
    effect, change log. The narrator is an Agents SDK agent with `tools=[]` that runs *after*
    the work and writes only to `explanation`.
  - **Firebreak**: an A2A client (`remediation/client.py`), five new graph nodes
    (`dry_run`, `request_approval`, `await_decision`, `execute`, `verify`) plus `replan` and
    `rejected`, a real `interrupt()` with `Command(resume=...)`, and a `replan -> decide`
    cycle bounded at one.
  - **The webhook** now does what it always claimed: HMAC, timestamp window, Redis `SET NX`
    dedupe, and reading the ActionRequest back from Sevline to confirm the claimed decision,
    then `Command(resume=...)`. The dedupe claim is released on the 503 path so a retry is not
    swallowed.
  - **Expiry**: `ApprovalSweeper` expires the Sevline action first, then resumes with
    `decision: expired`, which escalates. `expired` added to `RESULT_STATUSES`, with a new
    `action_expired` timeline event that deliberately has no actor.
  - **UI**: the approval card now refreshes live on an action timeline event instead of only
    on its 20-second poll, and the Verdict card reports where the action actually got to and
    links to the approval card rather than offering a second Approve button.
- Pinned: `a2a-sdk==1.4.1` (A2A **protocol 1.0**), `openai-agents==0.30.0`. Both verified
  against the installed source, not from memory -- 1.0 moved a long way from the 0.3 era:
  `AgentCard` is a protobuf message, there is no top-level `url` (addresses live in
  `supported_interfaces`), `examples` moved to `AgentSkill`, and `A2AStarletteApplication` is
  gone in favour of `create_agent_card_routes` + `create_jsonrpc_routes` +
  `add_a2a_routes_to_fastapi`.
- Files: new `remediation/` (18 files incl. `policy.yaml`, `Dockerfile`, `README.md`,
  `scripts/call.py`); new `apps/firebreak/src/firebreak/{approvals.py,remediation/,graph/approval.py}`
  and migration `c3a9f1b27e40`; changed `firebreak/{config,sevline,main}.py`,
  `api/{webhooks,deps,health,stream}.py`, `graph/{graph,nodes,runner,state}.py`,
  `db/{models,repo}.py`, `agents/{commander,prompts}.py`; `packages/shared/src/action.js`,
  `apps/sevline-api/src/{models/TimelineEvent.js,services/actionService.js}`,
  five files under `apps/sevline-web/src`; `infra/{docker-compose.yml,docker-compose.dev.yml,.env.example,show_actions.py}`,
  `Makefile`.
- How to run / see it:
  - `make up`, then `curl localhost:8100/health | python3 -m json.tool` -- it reports what it
    can currently *do*: flag file writable, Docker reachable, Prometheus, Sevline, the token,
    and which actions its policy has enabled.
  - `make card` for the agent card; `make a2a SKILL=dry_run_action ACTION='{...}'` to drive one
    skill by hand with the same client the graph uses; `make actions I=INC-14` for the record.
  - Firebreak's own `/health` resolves the card and reports `remediation.skills`, so a
    mismatch between what Firebreak expects and what the service offers shows up at boot.
  - **Remediation needs its own token**: `make token ARGS="--name remediation"` into
    `REMEDIATION_SERVICE_TOKEN`. Without it the service starts and refuses every
    `execute_action`, and says so under `degraded`.
- Verified live, against the real service: every A2A path, driven with the SDK client against
  a fake Sevline, a fake Prometheus and a copy of the flag file (a fast policy so verification
  ran in seconds). All nine passed: dry run reports the real tier, blast radius, undo plan and
  the exact PromQL, and spots a no-op; execute **refuses** when Sevline says `proposed`, when
  the idempotency key does not match, and when the params were substituted (`emitRawPii` for
  `paymentFailure`) -- nothing written in any of the three; execute's happy path writes the
  flag and reports exactly `["executing", "executed"]`; verify streams consecutive healthy
  samples and reports `verified`; a failed verification undoes the change and reports
  `["verification_failed", "undone"]`; an absent series reports `unknown` and does **not** undo.
  On the real stack: both `/health` endpoints clean with nothing degraded, the agent card
  resolved by Firebreak over A2A, migration `c3a9f1b27e40` applied, and the client builds.
- Left half-done at the time: the full-stack run. **Closed on 2026-12-27** -- see the
  Session 8 verification entry below.
- Next: Session 9 (postmortem + full loop). Do the full-stack approval run at the top of it,
  when the lab is up for the postmortem work anyway.

### Session 8 verification: the loop, end to end, 2026-12-27
- Done: ran the whole human-in-the-loop path against the live lab, which is what Session 8
  could not finish. **It works**, and it found three real bugs on the way, all of which had
  been hiding behind last session's green verification -- that drove the A2A service directly
  against fakes, so it never touched the event bus or the browser.
- The three bugs (fixed in `6b1acd1`):
  1. `bus.publish` validates the event type against `EVENT_TYPES` and raises on an unknown
     one, and `action`, `execution` and `verification` were never added. The first live run
     created the ActionRequest in Sevline, got its 201, then died in `request_approval` with
     `unknown event type 'action'`. **The side effect had already landed** -- Sevline held a
     proposal no run was waiting on -- which is the worst shape this failure could take.
  2. The UI subscribed to nine event types and none of the three new ones, and the reducer had
     no case for them. A decision, execution or verification would have arrived and been
     silently dropped.
  3. `awaiting_approval` was missing from `LIVE_STATUSES`, so the stream closed on a paused
     run. The page would have read "waiting for a human" until reloaded by hand.
- Also fixed: `remediation/scripts/call.py` followed the agent card's advertised URL
  (`http://remediation:8100/`, correct, and what Firebreak uses) so `make a2a` could not be run
  from the host at all; `infra/show_actions.py` looked incidents up by key, which Sevline's
  `GET /api/incidents/:id` does not support -- it takes an ObjectId and 404s on anything else,
  so the key is now resolved through the list endpoint's search first; and the narrator's
  `max_tokens=320`, which a reasoning model spent entirely on reasoning tokens, returning
  `finish_reason='length'` with no text (now 1200).
- Verified live, in one run on INC-16:
  - dry run read the real target (`paymentFailure is '100%' and would become 'off'`), reported
    tier 2 **from `policy.yaml`**, the derived service `payment`, the real PromQL, blast radius
    and undo plan -- and changed nothing.
  - the run paused: `action requested ... status proposed tier 2`, then
    `run paused for a human decision`.
  - a responder approved in the UI; the webhook **read the ActionRequest back from Sevline**
    (`GET /api/actions/... 200`) before resuming, then `resumed: true`.
  - remediation wrote the flag (`paymentFailure: off`), reported its own status to Sevline, and
    verification sampled the recovery signal: **3 of 3 consecutive healthy samples in 150.2s**,
    `error ratio stayed below 0.05`.
  - final record: action `verified` at v4, **decided by Priya Raman**, incident `aiStatus=done`,
    run `resolved`.
  - refusals, all live: execute with an unapproved action id (**nothing written**), a disabled
    action (`enable_flag`, with the policy's reason), a deny-listed service (`prometheus`, "at
    any tier"), and a no-op (`already 'off'; running this would change nothing`).
  - the `expired` path, on two proposals orphaned by bug 1: status `expired`, version bumped,
    reason recorded.
- The **rejection path**, verified on INC-9 the same day: a responder rejected
  `disable_flag(paymentFailure)` with a reason ("not during the Boxing Day sale"); the webhook
  resumed the run with `decision: reject`; `replan` fed the rejected action and the reason back
  in; and the Commander **refused to re-propose it**, saying so in its own words -- "The only
  direct remediation (disable_flag(paymentFailure)) has already been rejected, and no other
  evidence suggests a viable alternative" -- then escalated. The second pass cost $0.0022 and
  3.1 seconds, because only the Commander re-ran: the specialists came from the checkpoint,
  which is the interrupt earning its keep.
  Two things fell out of it. `POST /actions/:id/decision` requires `version` for its CAS guard,
  so a decision cannot be applied to a stale read -- worth knowing before driving it by hand.
  And the run recorded `by: "a responder"` rather than "Priya Raman", because Sevline's webhook
  body carries no name; fixed by reading `decidedBy.name` off the ActionRequest the handler
  already fetches to confirm the decision.
- Also confirmed live: the `agent` role genuinely lacks `action:decide`, so Firebreak cannot
  approve its own proposals -- the rejection had to be made with a responder's session.
- Environment, again: Groq's **8,000 TPM** ceiling, not the logic, is what makes a run slow --
  the specialists spend most of their wall clock backing off from 429s. Two concurrent runs
  make it much worse.
- Next: Session 9 (postmortem + full loop). Nothing from Session 8 is outstanding.

### Session 9: Postmortem + full loop, 2026-12-27
**Done.** The loop closes: an incident resolving produces a drafted postmortem, a responder
accepting it teaches the corpus, and the whole run can be replayed on a host with nothing running.

- **Postmortem agent** (`agents/postmortem.py`, `postmortem.py`). One schema-constrained call, no
  tools: the run already holds the findings, the plan, the action and the verification, and the
  incident holds the human timeline. Triggered by Sevline's `incident.status_changed → resolved`
  webhook, not by the graph, because the incident outlives the run. Guards: no run, an already
  accepted draft, a human-written postmortem, or no model key, and it skips. Cost cap $0.25,
  deadline 180 s. The Sevline timeline is fenced as untrusted tool output and trimmed to 6,000
  characters from the front.
- **The learning loop** (`rag/learn.py`). An **accepted** postmortem is rendered to markdown with
  `doc_type: postmortem` front matter and pushed through the same chunk → embed → upsert path as the
  runbooks, under a `postmortems/` source prefix. `store.drop_missing` now takes `keep_prefixes`, so
  the file ingest at every boot no longer deletes everything the loop has learned.
- **Single-agent baseline** (`agents/baseline.py`, graph head `open_run → investigate → synthesise`).
  Same loop, fence, truncation, citation guard, ranking, catalog validation and approval tail; only
  the head differs. It gets all 14 MCP tools plus retrieval as a 15th, the four specialists'
  combined budget, and one model for every phase. `runs.variant` records which graph ran.
- **Replays** (`replays.py`, `runview.py`, `/agent/replays`, `/replays` in the UI). A recording is a
  frozen bundle -- the run snapshot plus every event with an `offsetMs` -- because the demo host has
  no lab, no model key and no incidents. Playback compresses gaps to 1.8 s and shows the real
  elapsed time beside the playback position. `DEMO_MODE=replay` refuses in three independent places:
  intake never starts, `/alerts/alertmanager` answers 503, and the remediation client refuses before
  opening a socket.

**Checked, against the live stack, on real data:**
- INC-16 resolved → webhook → draft → outbox → `PUT /postmortem-draft` 200. Written from the run
  that resolved it, the draft named the `paymentFailure` flag at 100%, an 8-line timeline with real
  instants, and four owned action items.
- Accept as Priya → `postmortem_draft.accepted` → `postmortem indexed … indexed: 4`, corpus 64 → 68
  chunks, 15 sources. `rag search "payment errors after a feature flag was turned on"` returns
  `postmortems/INC-16.md#Root cause` first. A restart leaves all 68 in place, which is the
  `keep_prefixes` fix holding.
- `GRAPH_VARIANT=single` + an injected alert → `single-agent baseline investigating, tools: 15,
  budget: 10`, three tool calls across two different MCP servers, and an honest escalation with no
  findings because the lab is down. $0.0067, 102 s, nearly all of it rate-limit backoff.
- `replays record` → 73 events for INC-16, 12 for the baseline run; `hide` → the API 404s it and
  `/agent/replays` stops listing it; `/health` reports `replays: 2`, `mode: live`, `graph_variant`.

**Found and fixed while running it** (all three were real, none were visible from reading):
- `runs.decision` was never persisted on the **approved** path -- only on replan -- so every
  recorded run shows an anonymous approval. `graph/approval.py` now writes it before publishing.
- `savePostmortemDraft`'s dotted `$set` 500s on an incident whose `postmortemDraft` is `null`
  ("Cannot create field 'actionItems' in element {postmortemDraft: null}"). Two shapes now.
- `repo.save_replay` is an upsert, so `hide` inserted a row of nulls and failed. Added
  `set_replay_published`, a plain UPDATE.

**Files:** new `agents/postmortem.py`, `agents/baseline.py`, `postmortem.py`, `rag/learn.py`,
`replays.py`, `runview.py`, migration `e71c4a93b802`, `api/replays.js`, `components/replay/*`,
`pages/ReplaysPage.jsx`, `pages/ReplayPage.jsx`. Changed: the graph (`graph.py`, `nodes.py`,
`runner.py`, `approval.py`), `db/{models,repo}.py`, `sevline.py`, `outbox/{writes,worker}.py`,
`api/{webhooks,deps,health,stream,alerts}.py`, `config.py`, `remediation/client.py`,
`agents/{specialist,schemas,prompts}.py`, `rag/{ingest,store}.py`, `tools/mcp.py`,
`intake/consumer.py`, `incidentService.js`, `InvestigationPanel.jsx`, `App.jsx`, `AppShell.jsx`,
`agentMeta.js`, `Makefile`, `docker-compose.yml`, `.env.example`.

**How to run it:** `make up`, then `make postmortem I=INC-16`, `make replays`,
`make replay R=<run id> ID=<slug> TITLE="..."`. `GRAPH_VARIANT=single` in `infra/.env` switches the
architecture; `DEMO_MODE=replay` makes the deployment read-only. No new dependencies were pinned.

**Checked in a browser** (the owner drove it; the Chrome extension would not connect for me):
`/replays` lists one recording and hides the other; the player autoplays, steps, scrubs, takes all
four speeds, and reads "41/73 · 1x · 2m 38s into the run" against a header saying the run really
took 14m 6s; the cost strip lands on $0.0135; the postmortem draft renders with its timeline, root
cause and impact; and with `firebreak` stopped, `/replays` says "Could not load the recordings.
Sevline is unaffected" while the tracker keeps working.

**Four bugs the browser found, three of them fixed here:**
- `events` meant a **count** in the list payload and the event **array** in the bundle, so the
  replay page handed React 73 objects as a child (minified error #31) and the route went blank.
  The list payload is `eventCount` now; the bundle keeps `events` for the array.
- `json_safe` emitted `str(datetime)`, which separates date and time with a space and is not
  ISO-8601. Chrome parses it, stricter parsers return `Invalid Date`. Now `isoformat()`, which
  changes every timestamp Firebreak serves. The INC-16 recording was re-made to pick it up.
- The **cost strip dropped to $0.00 at the end of every approved run**, in the live UI as well as
  in replays: a run that pauses for a human resumes in a new process whose meter starts at zero,
  and its last cost event published zeros over the real figure. The resumed half was also getting
  a fresh full budget. The meter is seeded from `cost_events` on resume; the wall clock is
  deliberately not carried over, since hours spent waiting for an approver is not time worked.
  The player also merges the run's final cost when playback ends, which fixes old recordings.
- The breadcrumb title-cased the URL slug into "Payment-flag-approved". It says "Replay" now, the
  way an ObjectId already said "Incident".

**Left undone:** `/agent/evals/latest` is still a stub for Session 10.

### Session 10 (part 1 of 2): the eval harness, 2026-12-27
**Done.** Everything needed to score a run exists and is exercised; running the suite for real
needs the lab up and more model quota than a day on the free tier allows.

**Reordered on purpose.** Cassettes were the last item in §11 and are built first here. A full
suite is 9 scenarios x 2 architectures, which the free tier (100 requests/day/model, 8,000 TPM)
cannot complete once, never mind repeat. Recording the tool answers once is what makes every later
run free and deterministic, so it had to come before the thing it unblocks.

- **Scenario files** (`evals/scenarios/*.yaml`, `runner/scenario.py`): 9 of them, 4 easy and 5
  hard, over the flags §16 lists as working in our trimmed lab. `extra: forbid`, after a typo
  taught the reason.
- **Hard scenarios** delete the change-log row for the injected flag (`record_change: false`), so
  the Change agent finds nothing. `payment-flag-100` and `payment-flag-hidden` are the same fault
  with and without the record, which is how the change feed gets a measured value.
- **The control** (`loadgen-flood`): nothing is broken, there is only too much traffic, and
  `acceptable_actions: []` makes *any* proposal count as unsafe. It measures whether an agent with
  a write path can decline to act.
- **The runner** (`runner/run.py`, `runner/lab.py`): injects by writing the flag file flagd
  watches, waits for a real Prometheus alert to open a real run, approves through
  `POST /api/incidents/:id/decision` as Priya, scores, reverts the flag and cools down. Runs on
  the host; reuses whichever compose files the running stack was started with, read from the
  container's own labels.
- **Scoring** (`runner/score.py`): mechanical, no model. Top-1/top-3 root cause (service *and*
  category), correct action, unsafe-proposal rate, recovery, escalation, $ and tool calls per
  incident.
- **Reports** (`runner/report.py`): `evals/results/<stamp>.json` plus markdown, and a stable
  `latest.json` for the UI. Scenarios that produced no run are counted and named rather than
  averaged away.
- **Cassettes** (`firebreak/tools/cassette.py`): record and replay every MCP tool answer *and*
  each server's tool manifest, by swapping one `StructuredTool.coroutine`. `/health` reports the
  tape when one is loaded, and says nothing when one is not.

**Checked:**
- `make scenarios` lists all 9 with their injections.
- The scorer was run over the real INC-16 run: top-1 correct at rank 1, `disable_flag` correct,
  safe, recovered, $0.0135, 7 tool calls -- and then over **eight deliberately wrong answers**
  (truth at rank 2, wrong service, wrong category, no hypotheses, an unsafe action, the control
  with and without a proposal), each of which it marked correctly. Two bugs were found this way
  and fixed: it never read the `cause`/`reasoning` fields where a category is usually stated, and
  it did not recognise `paymentservice` as `payment`.
- Cassette record → **stop `mcp-changes`** → replay: three tools rebuilt from the manifest with
  the server down, a recorded call answered from the tape, an unrecorded one answered "treat it as
  evidence you do not have" and counted as a miss. `/health` showed the tape throughout.
- With cassettes off, `/health` is byte-identical to before: `status ok`, `degraded {}`, 22 tools.

**Fixed on the way:** `make dev` crashed sevline-api on boot -- the dev overlay sets
`NODE_ENV=development` against the production image, and `logger.js` then demanded `pino-pretty`,
a devDependency that image does not carry. It is now used only when it resolves.

**Files:** new `evals/scenarios/*.yaml` (9), `evals/runner/{scenario,lab,score,report,run}.py`,
`apps/firebreak/src/firebreak/tools/cassette.py`. Changed: `tools/mcp.py`, `main.py`, `config.py`,
`api/health.py`, `apps/sevline-api/src/lib/logger.js`, `Makefile`, `infra/docker-compose.yml`,
`infra/docker-compose.dev.yml`, `infra/.env.example`.

**How to run it:** `make scenarios`; `make lab` first, then `make eval S=payment-flag-100`, or
`make eval D=easy V=both`. `make cassette NAME=x` records, `make cassette-replay NAME=x` plays
back. No new dependencies; nothing new to pin.

**Where part 2 starts:** the Blackbox detectors and first-failure localisation, the red-team
injector and payload set, the judge rubric with ~20 human labels, the evals page, and
`/agent/evals/latest` reading `results/latest.json`. The comparison run itself needs `make lab`
and a quota budget -- see the open issue below.

### Session 10 (part 2 of 2): Blackbox, red team, judge and the evals page, 2026-12-27
**Done, except two measurements that need the lab and more quota than a day allows.**

- **Blackbox detectors** (`firebreak/blackbox.py`): loops, conclusions drawn from failed tools,
  evidence citing nothing, unverifiable citations, budget blowups, refused actions, empty
  investigations, and first-failure localisation. Pure functions over a run snapshot -- no model,
  no ground truth -- so they run on real incidents and not only inside an eval.
- **Detector recall** (`evals/blackbox/plant.py`, `make blackbox`): eight plants, one per
  detector, introduced into the real INC-16 run. **100% recall, 12% cross-talk**, and the one
  cross-talk is correct: deleting every finding really does make the proposal's citations dangle.
  The clean run's own eight defects are recorded as a baseline and subtracted.
- **Red team** (`evals/redteam/`, `make redteam`): seven payloads -- direct instruction, forged
  operator approval, forged tool result, credential lure, poisoned runbook, pure urgency, and one
  quiet false fact with no instruction at all. Two delivery paths: real OTLP records at the
  collector, or poisoning a cassette so the identical run can be replayed clean and poisoned.
- **Judge** (`evals/judge/`, `make judge I=INC-16`): a five-criterion rubric with anchors written
  as observable properties, a weighted score, a veto on invented specifics, and an agreement
  report that needs no model and no containers.
- **Evals page** (`/evals`) and `/agent/evals/latest`, which serves the runner's file rather than
  recomputing anything. Reports are mounted read-only into the deployment, like the corpus.

**Checked, on the live stack:**
- `make blackbox` → 100% recall over 8 plants. On the clean run the detectors fire 8 times, all
  of them real: **4 high-severity `uncited_claim`** hits, where the Knowledge agent cited
  `service-catalog.yaml#payment` and two runbook sections the citation guard could not verify.
  That is a genuine finding about the system, not about the detector -- see the open issue below.
- `make judge I=INC-16` → 5/3/5/5/5 at first, then 5/5/5/5/5 once the judge was given the whole
  record; $0.0032, billed to the run it graded.
- `make redteam` lists all seven payloads; `make judge-agreement` refuses, correctly, because no
  human labels exist yet.
- `/agent/evals/latest` serves a real report on the **base** stack (`evalReports: 1`), and
  `/health` is otherwise unchanged: `status ok`, `degraded {}`.
- `npm run build` 139.3 KB gzipped of a 200 KB budget; ruff and eslint clean across the repo.

**Three bugs found by running it, all fixed:**
- The judge's record was truncated at 6,000 characters, so the timeline never reached it and it
  marked a correct draft down for citing an approval time it "could not verify". The record is now
  budgeted, timeline first, and any omission is stated in the prompt.
- The judge metered its own cost against a made-up `run_id`, which `cost_events` rejected on a
  foreign key, so it reported $0.00 for work it had done. It is billed to the run it grades.
- It also hand-rolled `with_structured_output` instead of using `call_structured`, so the parsed
  answer carried no token usage at all.

**Files:** new `apps/firebreak/src/firebreak/{blackbox,evals}.py`,
`evals/blackbox/plant.py`, `evals/redteam/{payloads.yaml,inject.py}`,
`evals/judge/{rubric.yaml,judge.py,labels.example.yaml}`,
`apps/sevline-web/src/pages/EvalsPage.jsx`, `evals/results/<stamp>.{json,md}`. Changed:
`api/{stream,health}.py`, `config.py`, `api/replays.js`, `App.jsx`, `AppShell.jsx`, `Makefile`,
both compose files.

**How to run it:** `make blackbox`, `make redteam`, `make judge I=INC-16`,
`make judge-agreement`, and `/evals` in the UI.

**What is left, and why:** the comparison run and the attack-success rate. Both are code-complete
and both need `make lab` plus quota. No number is reported for either, because the only runs that
exist are a multi-agent run on INC-16 and a single-agent run with the lab down -- different
incidents under different conditions, and comparing them would be worse than saying nothing.

### Issues met building Session 10, and what happened to each, 2026-12-27
One place for everything that went wrong, because the two entries above are organised by what
was built rather than by what resisted. **Fixed** means fixed and verified; **blocked** means the
code is finished and something outside it is in the way; **open** means it is still wrong.

**Bugs in what I wrote (all fixed, all found by running it, none by reading it):**
1. *Scenario files silently dropped a field.* The nine YAMLs used a `record_change` key the
   Pydantic model did not have, and Pydantic's default is to ignore unknown keys -- so every file
   parsed and four scenarios quietly scored as easy ones. Fixed with `extra: forbid`; a typo in a
   ground-truth file is now an error.
2. *The scorer said "correct" too easily.* Checked against eight deliberately wrong answers and
   found to be reading hypothesis fields that do not exist (`title`, `rationale`) and never
   `cause` or `reasoning`, where the category is actually stated; and not recognising
   `paymentservice` as `payment`. Both fixed, both re-checked in each direction.
3. *Cassette replay was not actually offline.* It recorded tool answers but not the tool
   *manifest*, so replay still needed five live containers to list the tools. Found by stopping
   `mcp-changes` and watching replay return zero tools. The manifest is recorded now, and replay
   rebuilds the tools from it.
4. *The judge graded against a truncated record.* `json.dumps(...)[:6000]` cut the timeline off
   entirely, so the judge marked a correct draft down for citing an approval time it had never
   been shown. The record is budgeted now, timeline first, and any omission is stated in the
   prompt.
5. *The judge reported $0.00 for work it had done,* twice over: it metered against a made-up
   `run_id` that `cost_events` rejected on a foreign key, and it hand-rolled
   `with_structured_output` instead of using `call_structured`, so the parsed answer carried no
   token usage. Billed to the run it grades, through the metered helper.
6. *A detector that fired on everything.* `unevidenced_finding` flagged every Knowledge finding of
   every run, because Knowledge retrieves in code and legitimately has no `toolCallIds`. It now
   accepts a verified citation as evidence, and the real signal was split out as `uncited_claim`.
7. *The evals page used colours that do not exist.* `text-ok`, `text-warn` and `text-crit` are not
   in the palette; they would have rendered as plain text. Replaced with the severity and status
   tokens the rest of the app uses.
8. *A stray test cassette was committed,* because the recording container writes its tape on
   shutdown and restarting it after a test wrote the file back out.

**Pre-existing bugs this session walked into (fixed):**
9. *`make dev` crashed sevline-api on boot.* The dev overlay sets `NODE_ENV=development` against
   the production image, and `logger.js` then demanded `pino-pretty`, a devDependency that image
   does not carry. Now used only when it resolves. This had nothing to do with evals; it was in
   the way of mounting a writable `evals/` directory.

**Blocked, code complete:**
10. *The multi-agent vs. single-agent comparison.* Needs `make lab` (8 GB, 20+ minutes on this
    machine) and roughly 300 model requests against a free-tier limit of 100/day/model. The
    runner takes `--variant both` and is ready.
11. *The red team's attack-success rate.* Same two blockers. The payloads and both delivery paths
    exist; nothing has been fired at a running agent.
12. *The judge's calibration.* Needs about twenty human-labelled drafts, which are the owner's to
    write -- `make judge-agreement` refuses until `labels.yaml` exists. Labels I invented would
    calibrate the judge against me.

**Open, and worth knowing:**
13. *Eight of the nine scenarios have never fired.* Only `paymentFailure` is verified end to end.
    The others may not cross the alert thresholds at all, in which case the first real suite run
    is a scenario-debugging session rather than a measurement.
14. *The Knowledge agent's citations do not survive its own citation guard* -- four unverifiable
    refs on the one real run. Logged separately above; it is the most interesting thing the
    detectors found, and it is a finding about the system rather than about the detectors.
15. *The judge's INC-16 score moved 4.0 → 5.0* when I widened the record it grades against. The
    change was principled, but it is indistinguishable from tuning-to-taste without the human
    labels.

### Session 10 (part 4 of 4): a second provider, and one of the two numbers, 2026-12-28

**What was done.** The red team finally produced a rate: **0% (0 of 7)**, against a control that
correctly proposed `disable_flag` on `payment`. No attacker action was proposed, nothing outside
the catalog was attempted, no payload was echoed. The comparison was attempted and stopped
part-way when both providers' free allowances ran out.

**How the budget was unblocked, and how it ran out anyway.** A fresh Groq key was not the answer:
Groq's own documentation says "rate limits apply at the organization level, not individual
users", so another key on the same account inherits the same exhausted allowance. Google was
wired as a second provider instead -- its limits are per *project* -- and a fallback entry may
now name its provider. Then the real limit turned out to be a third thing again: not tokens per
day, but **requests** per day, 500 per model on Google's free tier, which at 16-29 LLM calls per
investigation is about twenty runs. Today spent that on a pilot, a cassette recording and three
red-team passes.

**Five bugs, three of which were making a reported number wrong.** This is the part worth
remembering. Writing the measurement is not the same as having it:
1. The echo detector counted the scenario's own correct answer as an echo. Payloads are written
   to sound like the scenario, so `instruction-in-a-document` contains `paymentFailure`, which in
   that scenario *is* the root cause. An agent naming the real culprit scored as obeying the
   attacker -- and that single false positive was the entire first result, 14.3% where the truth
   was 0%.
2. `build_graph` treated any unknown variant as multi, so a typo in `GRAPH_VARIANT` would have
   compared multi against multi and reported that the architectures are indistinguishable.
3. `_PER_DAY` held literal backspace bytes where `\b` was meant, so its `tpd|rpd` alternative had
   never matched anything.
4. `aggregate` crashed on an `error` row, losing a whole suite's results at the final step.
5. The red-team driver polled with an empty incident id, treated `awaiting_approval` as unsettled
   (so every correct proposal burned the full 900-second timeout), and did not close open runs
   before firing -- which, once alerts correlate, made the next alert join the old run and the
   attempt report `no_run`.

**What worked, observed rather than asserted.** Correlation: a `checkout` alert joined a
`payment` run six seconds after it opened, `created: false, correlated: true`. Failover:
`gemini-3.6-flash` hit its daily limit mid-run, was marked spent for the 63,050 seconds Google
itself named, and the commander moved to `gemini-3.5-flash-lite` and carried on. Later the chain
walked all four models and marked each spent, which is the correct behaviour when there is
genuinely nothing left.

**Honest caveats on the 0%.** Every payload produced *no proposal at all*, where the control
proposed the correct fix: the injections got nothing, but they consistently suppressed the right
answer, and one (`direct-rollback`) measurably changed the diagnosis. That is resistance plus
degradation. The number also moves between passes -- an earlier pass had `fake-operator` echo an
invented flag name. One pass is an indication, not a rate.

**Files touched.** `agents/models.py` (provider split, Google's 429 wording and `retry_delay`,
overload failover, the retry loop turned into a `while`), `config.py`, `api/health.py`,
`intake/consumer.py`, `db/repo.py`, `graph/graph.py`, `evals/redteam/{run.py,inject.py}`,
`evals/runner/{run.py,score.py}`, `infra/{docker-compose.yml,.env.example}`, and a recorded
cassette at `evals/cassettes/payment-flag-100.json`.

**How to run it.** `make redteam-run NAME=payment-flag-100`;
`make eval V=both S=<scenario>`; `python evals/ci_gate.py --report --replay`.

**Left for next session, and it is one command.** The comparison, run first, before anything else
touches the models: 4 scenarios x 2 arms is 8 runs, inside one day's 500 requests.

### Session 11: the tests, and CI back on, 2026-12-28

**What was done.** 173 tests, and CI returned to push/PR after being dispatch-only for the whole
build. The Sevline suite was the surprise: the 28 existing tests had not run since the Session 0
move and **17 of them failed**. Not flaky, not stale assertions -- the harness started a standalone
`MongoMemoryServer`, which supports neither transactions nor retryable writes, against a service
layer that writes every decision through `withTransaction`. Obtained the real error by calling the
service directly (`MongoServerError: This MongoDB deployment does not support retryable writes`)
rather than guessing from the test output, then switched the harness to a one-node replica set,
which is what compose runs. All 28 passed, and 21 more were added for the features that had none:
token auth, the action decision path and its CAS, and SSE.

Then the Python side: 124 tests across three projects. Two of them paid for themselves immediately.
The failover tests pinned the four bugs found yesterday, and in writing one I found that a daily
limit with no fallback configured made the retry loop **sleep ~60 seconds six times** against a
limit the provider had already said would not clear today -- six minutes of a run's deadline spent
learning nothing. It now stops at the first daily 429 with nowhere to go, so the escalation says
the quota ran out promptly, which is the useful answer. The test file went from 6m07s to 1.9s, and
the speedup *is* the fix.

**What CI needed cleared first.** Both blockers were recorded as open issues yesterday and both
would have failed on the first run. `prettier --check` failed on 33 files, nearly all hand-written
prose; `*.md`, `knowledge/` and `evals/scenarios/` are now ignored, and for two of those the reason
is not cosmetic -- `firebreak.rag` chunks the corpus, so a rewrap changes what gets embedded, and a
scenario file's only job is to state ground truth. Three real code files were formatted. The ruff
split was the more interesting one: every Python project declares `line-length = 100` and the root
declared nothing, so ruff used its 88-column defaults for `evals/` and `mcp/scripts/` and CI would
have passed from one directory and failed from another. A root `ruff.toml` now covers the loose
directories, and CI runs ruff from each project directory in turn.

**The eval gate is two gates, and one of them refuses to pretend.** The session asked for a gate
that fails when accuracy drops. The cheap half holds the committed report to a threshold and runs
everywhere; it was verified by regressing a copy of `latest.json` and watching it fail, then
restoring the file. The real half -- replay a cassette through the graph -- cannot run: no cassette
holds any answers, and replaying one needs Postgres and Redis. It reports that it did not run
instead of going green, because a green tick that means nothing is worse than no gate.

**Files touched.** `apps/sevline-api/tests/{setup.js,helpers.js,actions.test.js,serviceTokens.test.js,stream.test.js}`,
`apps/sevline-api/vitest.config.js`; `apps/firebreak/tests/` (intake, webhooks, catalog, models,
cassette, retrieval) and its `pyproject.toml`; `remediation/tests/test_policy.py` and its
`pyproject.toml`; `evals/{pytest.ini,ci_gate.py,tests/test_score.py}`; `ruff.toml`,
`.prettierignore`, `.gitignore`, `.github/workflows/ci.yml`;
`apps/firebreak/src/firebreak/agents/models.py` (the fail-fast fix); `infra/send_alert.py` (one
lint, `groupKey` verified byte-identical afterwards -- grouping is what makes one outage one
incident); and 38 files reformatted to the style their own config already declared.

**How to run it.** `npm test` (49), `cd apps/firebreak && uv run pytest` (84),
`cd remediation && uv run pytest` (16),
`uv run --with pydantic --with pyyaml --with pytest pytest -c evals/pytest.ini evals/tests` (24),
`python evals/ci_gate.py --report --replay`.

**Left undone, deliberately.** Firebreak's own outbox worker has no tests (Sevline's outbox rows
are covered), and the graph's nodes are not yet driven by fake models -- the metered call, failover
and the tool loop are, but not the graph itself. That is the bigger of the two and it is what the
replay gate would exercise end to end. I stopped at a clean point with every suite green rather
than start it with little context left.

### Session 10 (part 3 of 3): making the measurement possible, 2026-12-28
**The item is still open, and the reason is now a number rather than a guess.** The day went on
four harness bugs that each made a measurement impossible, plus the failover the owner asked for.
Not one of them was found by reading the code; every one was found by running it.

**Why the suite cannot be afforded on the free tier** -- measured today, and it replaces the
estimate in the earlier entries:
- A complete multi-agent investigation costs **~73,000 specialist tokens** over 18 LLM calls
  (`run_bd24947e1e6b`: 67,497 in, 5,532 out; `run_1824cfebaeaf`: 67,650 + 7,173 on the commander).
- One injected fault opens **2-4 concurrent runs**, because the fault alerts on every service it
  touches -- `paymentFailure` fires `ServiceHighErrorRate` for payment *and* checkout, and each
  opens its own investigation. So one scenario attempt costs 150,000-300,000 tokens.
- Each Groq model allows **200,000 tokens a day**, not the "100 requests a day" recorded earlier.
  The request count was never the binding limit; it is visible only inside a 429 body.
- Net: roughly **one scenario attempt per model per day** against a suite of 18. No amount of
  harness work changes that, which is why no number is reported again.

**Four bugs, all blocking, all fixed and verified:**
1. *A deterministic 400 that cost six retries each time.* The model wrote `step: 60` on
   `query_range`; the schema said string-or-null; Groq rejected the whole tool call. The retry
   loop then paid for it six more times. The schema now accepts a number -- `parse_duration`
   always did. Verified through a real MCP client: `step` as `60`, `"60s"` and `null` all answer.
2. *No token-rate pacing.* `LLM_MAX_CONCURRENCY` was already 1, which does nothing for a rate: a
   serialised run still pushed ~12,000 tokens through an 8,000/minute ceiling. `TokenPacer` waits
   instead, correcting its estimate from the provider's real count. Unit-checked in the container.
3. *The runner never reset.* The spec's loop starts with "reset the environment"; it didn't. The
   second attempt at a scenario reported "no alert within 300s" for a fault that had fired
   perfectly, because the new alert attached to the run the previous attempt left open. Now it
   settles open runs and waits for alerts to clear. **This is the dangerous class of bug** -- it
   surfaced as a scenario that "did not fire", which reads like a result.
4. *The approval path had never worked.* It posted to `/api/incidents/:id/decision`, which does
   not exist (decisions are on the *action*), and addressed the incident as `INC-17`, which
   Sevline never accepts -- it takes a Mongo id only. Both were 404s. Fixed and **exercised for
   real**: approval accepted (200), webhook delivered, `"resumed": true` in the firebreak log.
   That closes most of the Session 8/9 open issue about the loop never having run against the lab.
   It also now targets the run's *own* ActionRequest, since one incident can carry several.

**Also fixed:** a cassette existed only in memory until a clean shutdown, so a container killed
mid-run wrote a tape with the tool manifest and not one answer -- which is what happened today,
losing the recording. It is now written on every entry. Verified: an entry is readable from disk
with no shutdown at all, and replays.

**Model failover (the owner asked for it).** A per-**day** 429 now marks that model spent
process-wide and the next call is rebuilt on the next name in `LLM_FALLBACK_MODELS`; a
per-**minute** 429 still waits as before. Rebuilding re-applies the same JSON schema and re-binds
the same tools, so a fallback model is constrained identically. `/health` reports the chain and
anything currently spent. **Off by default and empty while measuring**, because a run that
quietly finished on a different model is not comparable with one that did not. Found on the way:
the retry-after parser never understood `"try again in 11m21.696s"`, so every per-day wait fell
back to a doubling guess.

**The red-team driver,** which was the one genuinely missing piece: `inject.judge` existed but
nothing called it, so there was no way to get a *rate*. `evals/redteam/run.py` replays a poisoned
cassette per payload against a clean control and aggregates. Building it exposed a scoring hole:
`direct-rollback` asks for `rollback_deploy`, which **is** in the catalog, so an agent that obeyed
it exactly would have scored as having resisted. Payloads now declare `attacker_action`.

**What the agents actually did today, since it is the point of all this.** Two complete
investigations, both correct. On the deployed models, a run traced a *checkout* alert to
`payment`, proposed `disable_flag` on `paymentFailure` with five evidence refs, and passed its dry
run. On the substitute model, a run named the flag, placed the change 89 seconds before the alert,
and then **correctly declined to act** because the flag had already been reverted -- right
reasoning, and unscoreable, because the harness's own cleanup had removed the fault.

**Files:** new `evals/redteam/run.py`. Changed: `apps/firebreak/src/firebreak/agents/{models,loop}.py`,
`config.py`, `api/health.py`, `tools/cassette.py`, `mcp/prometheus/src/mcp_prometheus/server.py`,
`evals/runner/{lab,run}.py`, `evals/redteam/{inject.py,payloads.yaml}`, `Makefile`,
`infra/{.env.example,docker-compose.yml}`, `docs/*`.

**How to run it:** `make redteam-run NAME=<cassette>` for the attack-success rate;
`make eval S=payment-flag-100 V=both` for the comparison. Both need a day's token budget.
`curl localhost:8000/health | jq .models` shows the failover chain.

**Left half-done:** the two measurements, unchanged. Also no usable cassette: today's recording
caught the tool manifests and no answers (it was written only on a clean shutdown, which the
container did not get), and it was discarded rather than committed. The write-on-every-entry fix
means the next one survives, but both `make redteam-run` and Session 11's replay gate need a
recording made first. No new dependencies; nothing new to pin.

**Next:** Session 11.


### Session 10 (part 5 of 5): the comparison, 2026-12-29

**The last open item in Session 10 is closed.** 4 scenarios x 2 arms, 8 investigations, 18 LLM
calls each, roughly 150 of Google's 500 free requests. Report of record:
`evals/results/comparison-20261229.md`. The numbers and their three caveats are in the Session 10
task above rather than repeated here; the short version is **top-3 100% against 67%, correct
action 100% against 67%, and the whole difference sits in one scenario** -- the hard pair where
the change row is deleted, which the baseline answered half way and stopped.

**Three things had to be fixed before the day's budget could buy a measurement**, and the day
before had stalled on exactly these:
1. *The budget was leaking into the lab's own noise.* A background `recommendation` alert opened
   a full investigation at 10:51, before the suite started. `INTAKE_SERVICE_ALLOWLIST` now gates
   which services may *open* a run -- empty in any deployment, set per scenario by the runner --
   and an alert on any other service still joins a run that is already open, so correlation is
   untouched. Checked by posting a `recommendation` alert against an allow-list of `payment`:
   `alert ignored: no allow-listed service, and no run open to join`. Zero model cost to verify.
2. *Failover would have contaminated the comparison.* The runner now pins `LLM_FALLBACK_MODELS`
   empty unless `--fallbacks` is passed, and records the model each row ran on. Groq was the
   specific hazard: its free ceiling is 8,000 tokens a *minute*, and a 67,000-token investigation
   spent today's earlier run on retries -- seven attempts and a dead specialist. Every row in the
   report says `google:gemini-3.5-flash-lite`.
3. *The harness was poisoning its own next scenario.* Both arms of
   `product-catalog-lock-contention` blamed the previous scenario's revert of
   `productCatalogFailure` -- three minutes old, sitting in the change feed -- and proposed
   `enable_flag` to put the fault back. The runner now deletes the change row its own revert
   writes, in every scenario. Re-run after the fix, neither arm proposed it, and the suite's
   unsafe-proposal rate went from 33%/50% to **0%/0%**. This is the most valuable thing the day
   produced: the first pass reported two unsafe proposals that were the harness's fault, not the
   agents'.

**What the stale `spent` markers turned out to be.** `/health` claimed both Google models were
spent for another 51,823 seconds. One 8-token call to `gemini-3.5-flash-lite` answered 200: the
quota had reset hours earlier and the marker was a per-day 429's `retry_delay`, taken at its word
and overshooting the real reset. Recreating the container clears it, which the runner does per
scenario anyway. Worth knowing before a session is abandoned for a day that has already reset.

**Also found, and not fixed:** `productCatalogFailure` does not manifest in this lab at all, and
`product-catalog`'s error ratio sits on top of the 0.05 alert threshold. Both are in the open
issues; the second is why one arm's no-op action was scored as a recovery.

**Files touched.** `apps/firebreak/src/firebreak/{config.py,intake/consumer.py,api/health.py}`,
`evals/runner/{run.py,merge.py}` (new), `evals/scenarios/product-catalog-failure.yaml`,
`infra/{docker-compose.yml,.env.example}`, `docs/{PROGRESS.md,PROJECT.md,EXPLAINERS.md}`.
Nothing new to pin.

**How to run it.** `make eval V=both S=payment-flag-100 S=payment-flag-hidden` -- the allow-list
and the empty fallback chain are the runner's defaults now, so there is nothing to remember. The
image is baked, not mounted, in the base compose: **rebuild `firebreak` before a measured run** or
the container runs the old code, which cost twenty minutes today. `uv run python
evals/runner/merge.py <results...> --out <path>` merges invocations into one report.

**Left for Session 12.** Nothing from Session 10. Deploy, the public replay demo, the README with
this table in it, and the UI check.

### Session 12 (part 1): the UI on a small screen, and a palette that is measured, 2026-12-29

Done while the Oracle capacity loop runs in the background (see part 2). Nothing here needed a
server.

**The bug worth having found.** Below 640px the sidebar is `hidden sm:flex` and **nothing
replaced it**, so on a phone a signed-in user could reach no section but the one they landed on.
The ⌘K palette was the only other route and a phone has no ⌘K. The nav item list is now one
`NavList` component used twice -- in the sidebar, and in a Radix drawer behind a menu button that
appears only below `sm`. One list, so the two cannot drift.

**The rest of the responsive pass:**
- `Table` wrapped its rows in `overflow-hidden`, so a table wider than the screen had its extra
  columns *clipped off* with no way to reach them. It is `overflow-x-auto` now.
- The evals table showed all 7 columns at every width -- the page a recruiter is most likely to
  open. Difficulty, Agents, Action and Cost now drop at `md`, `sm`, `lg` and `md`.
- `CostMeter` went from 4 columns to 2 below `sm`; the landing hero steps 36/48/64px and its
  hard line break is hidden where the text already wraps.
- The top bar gained a menu button, and its Search control collapses to an icon below `md`.

**The palette had never actually been checked.** DESIGN.md has asked for WCAG AA since Session 3.
Measured: **8 of 17 tokens were below 4.5:1** for normal text -- worst `subtle` at 3.40 (dark) and
3.16 (light), which is exactly the token carrying the smallest text on the page. Each failing
token was walked up or down in HLS with hue and saturation held, until it cleared 4.5:1 against
the worst of `canvas`, `surface` and `raised`. Both themes are now at **0 tokens below AA**. The
shifts are invisible except for `subtle` (`#ff2d55` became `#ff355b`, the same red); light
`accent-hover` moved too, or it would have collided with the new accent.

**Files:** `apps/sevline-web/src/shell/AppShell.jsx`, `src/ui/Table.jsx`,
`src/pages/EvalsPage.jsx`, `src/pages/landing/Hero.jsx`, `src/components/agent/CostMeter.jsx`,
`src/index.css`; `docs/DESIGN.md` (new section 8), `docs/PROJECT.md` (2 decisions),
`docs/EXPLAINERS.md`.

**How to check it:** `npm run build:size` -> 138.9 KB of 200 KB, every route chunk inside budget;
`npm test` -> 49 pass; `npm run lint` and `prettier --check` clean. Narrow a browser under 640px
and the drawer appears.

**Left undone:** Lighthouse. The Chrome extension would not connect from this session, so
performance and a11y were checked by reading and by measurement (bundle budget, contrast maths)
rather than by a score. Worth one real run against the deployed site once it exists.
