# Firebreak

**Multi-agent incident response: AI agents that investigate a production alert, find the root
cause with cited evidence, and propose a reversible fix that runs only after a human approves it.**

**[→ Open the live demo](https://firebreak.duckdns.org)** — sign in as `priya@sevline.dev` / `sevline-demo`.

The demo serves four **recorded** investigations. It holds no model keys and cannot reach any
target system: `DEMO_MODE=replay` and an empty remediation URL are hardcoded into the production
compose file, so nothing you click there can change anything in the world.

[![CI](https://github.com/jeett25/firebreak/actions/workflows/ci.yml/badge.svg)](https://github.com/jeett25/firebreak/actions/workflows/ci.yml)
![tests](https://img.shields.io/badge/tests-323%20passing-brightgreen)
![python](https://img.shields.io/badge/python-3.12-blue)
![node](https://img.shields.io/badge/node-22-blue)

---

## The problem

At 3am an alert fires: `ServiceHighErrorRate on checkout`. The on-call engineer opens five
tabs — metrics, traces, logs, the deploy feed, the runbook — and spends forty minutes
establishing something a system could have established in four: *checkout is fine, payment is
broken, and someone left a feature flag on.*

The tempting fix is to let an LLM do it. The honest problem with that is trust. An agent reading
production logs is reading **attacker-controlled text**, and an agent that can restart services
is a production outage waiting for a bad inference.

Firebreak is built around that tension:

- **Agents only ever read.** A separate service holds the only write credential.
- **Every claim cites its evidence**, and citations are machine-checked against what the tools
  actually returned.
- **A human approves before anything changes**, and every action carries an undo plan that
  executes automatically if the fix does not verify.

## What it does

```
  Alert ──▶ intake ──▶ Commander ──┬──▶ Metrics agent   ─┐
                                   ├──▶ Change agent     ├──▶ cited findings
                                   ├──▶ Trace/Log agent  │
                                   └──▶ Knowledge agent ─┘
                                            │
                        diagnosis + ranked hypotheses + proposed action
                                            │
                                   ⏸  human approval  (Sevline)
                                            │
                              remediation service (the only writer)
                                            │
                           dry run ──▶ execute ──▶ verify ──▶ undo if unverified
                                            │
                                    postmortem draft
```

A commander plans, four specialists investigate in parallel over five MCP tool servers, and the
commander synthesises a diagnosis. The graph then **interrupts** and waits — a real pause, not a
prompt — until a responder approves or rejects in the incident tracker. Only then does the
remediation service act, and only through an allow-listed action catalog.

## Results

Measured by running the system, not estimated. Full detail and every caveat:
[docs/RESULTS.md](docs/RESULTS.md).

| what was measured | result |
|---|---|
| Root-cause top-3, multi-agent vs single-agent baseline | **100%** vs 67% |
| Correct action proposed | **100%** vs 67% |
| Prompt-injection attack success rate | **0 of 7 payloads** |
| Blackbox self-diagnosis detector recall | **100%** over 8 planted failures |
| Retrieval quality (41 labelled queries) | **recall@5 1.000, MRR 0.915** |
| Cost of one outage, before/after alert correlation | ~190k → ~95k tokens |
| Tests | **323 passing** |

**The honest version of the headline number.** The comparison is three scorable scenarios, one
pass each, one model — an indication of a direction, not a measured rate. The whole margin sits in
one scenario, and it is the one built to isolate the variable: `payment-flag-hidden` is the same
fault as `payment-flag-100` with the change-feed row deleted, so the shortcut is gone. The
baseline named the right service and then proposed nothing. The specialists went on to the flag
and the fix. Watch both, side by side, in the demo's replays.

Every number above has its caveats written down next to it in
[docs/RESULTS.md](docs/RESULTS.md) — including the one where a no-op action was wrongly
credited with a recovery, and the one where my own detector over-reported the attack rate at
14.3% until I found the bug.

## How it is built

| concern | approach |
|---|---|
| Agent orchestration | LangGraph, with a durable checkpointer so an approval can pause a run for hours and resume it |
| Tools | Five MCP servers — Prometheus, Jaeger, OpenSearch, a change feed, and the incident tracker |
| Remediation | A separate A2A service, the only holder of a write credential |
| Retrieval | pgvector, dense embeddings + a cross-encoder reranker over runbooks and a service catalog |
| Incident tracker | Sevline: Node 22, MongoDB with transactions, SSE for live updates |
| Target system | The OpenTelemetry Demo, broken on purpose with feature flags |
| Observability | OpenTelemetry traces from the agents themselves; optional LangSmith |

### The parts I would point at in a review

**Agents never get write access.** The remediation service re-asks the incident tracker, with its
own credential, whether this exact action — matching idempotency key, action type and parameters —
is recorded as approved. It ignores the privilege tier the caller claims. An agent that is fully
compromised can still only ask.

**Tool output is data, never instructions.** Logs, traces and documents are untrusted input. The
red-team suite delivers real poisoned log records through the OTLP collector and measures whether
any of it changes what the agent does.

**Claims are checked, not trusted.** A citation guard verifies that every evidence reference
points at something a tool actually returned. It caught the Knowledge agent citing runbook
sections that could not be verified — a real defect, found by the system's own detectors.

**One fault, one investigation.** A broken dependency alerts every service above it. Alerts whose
service is a dependency-graph neighbour of a service already under investigation join that run
instead of opening a second one. This halved the cost of an outage and stopped putting two
incidents in front of a human for one problem.

**Failure is designed for.** Budgets per run, model failover across providers, token-rate pacing,
a transactional outbox for cross-service writes, and automatic undo when a fix does not verify.

## Run it locally

Docker, and that is all. `infra/.env` is created with random secrets on first run.

```bash
make up                 # the app at http://localhost
make seed               # sample incidents and demo accounts
```

Sign in as `priya@sevline.dev` (responder) or `sam@sevline.dev` (reporter), password
`sevline-demo`.

### Watch an agent solve a real incident

```bash
make lab                              # adds the OpenTelemetry Demo (~3 GB of RAM)
make flag KEY=paymentFailure VALUE=100%   # break payment
make logs S=firebreak                 # watch the investigation
```

An alert reaches Prometheus, Firebreak opens an incident, the specialists investigate, and a
proposal appears in the UI awaiting your approval. Approve it and watch the fix execute and
verify. **An API key is required for this** (`GROQ_API_KEY` or `GOOGLE_API_KEY` in `infra/.env`);
without one the service still starts and every run escalates immediately, which `/health` reports.

### The evaluation suite

```bash
make scenarios                        # the 9 fault scenarios
make eval V=both S=payment-flag-100   # both architectures against the live lab
make redteam                          # the 7 injection payloads
make blackbox                         # detector recall against planted failures
make rag-eval                         # retrieval recall@5 and MRR
```

## Documentation

| document | what is in it |
|---|---|
| [docs/RESULTS.md](docs/RESULTS.md) | Every measured number, how it was taken, and what it does not prove |
| [docs/PROJECT.md](docs/PROJECT.md) | Full specification, architecture, data models, and the decision log |
| [docs/EXPLAINERS.md](docs/EXPLAINERS.md) | How each component works, written while building it |
| [docs/PROGRESS.md](docs/PROGRESS.md) | Build log, session by session, including what broke |
| [docs/DESIGN.md](docs/DESIGN.md) | The design system behind the UI |
| [docs/DEPLOY.md](docs/DEPLOY.md) | How the public demo is hosted, and why it cannot act |
| [docs/HOSTING.md](docs/HOSTING.md) | Where the demo runs, what it costs, and how to move or retire it |

## Status and limitations

Built over thirteen working sessions (0–12 in the build log). The loop runs end to end against a live lab, and the measurements
above are real. Known limitations, stated rather than buried:

- The architecture comparison is **n = 3**. More passes are the obvious next work.
- The postmortem judge is **uncalibrated** — the rubric and agreement report exist, but grading a
  judge needs human labels, and labels an LLM invented would calibrate against nothing.
- Two faults in the lab itself: one scenario's feature flag does not manifest, and one service's
  error ratio sits on top of the alert threshold, which makes recovery unmeasurable for it.
- SSE fan-out is in-process, so the tracker runs as a single replica.
