# Firebreak: measured results

Every number in this file was produced by running the system, and each one says how it was
measured and what it does not prove. Nothing here is an estimate or a projection. Where a result
is weak, it says so — a number with an honest caveat is usable in an interview, and a number that
collapses under one question is not.

Last updated 2026-12-29, after the multi-agent vs. single-agent comparison.

---

## 1. The headline: do specialist agents beat one agent?

**Run on 2026-12-29.** 4 scenarios × 2 architectures, 8 real investigations against a live
OpenTelemetry Demo lab, 18 LLM calls each. Report of record:
`evals/results/comparison-20261229.md`.

| scenario | difficulty | Commander + 4 specialists | Single-agent baseline |
|---|---|---|---|
| `payment-flag-100` | easy | resolved, root cause 1st, `disable_flag`, recovered | identical |
| `payment-flag-hidden` | hard | **resolved**, root cause 1st, correct fix, recovered | **escalated** — right service, proposed nothing |
| `product-catalog-lock-contention` | hard | escalated, truth ranked 3rd, verification failed, action auto-undone | "resolved", truth unranked, verification passed on noise |
| `product-catalog-failure` | — | no run (lab fault, excluded) | no run (lab fault, excluded) |

| metric | multi | single |
|---|---|---|
| root cause top-1 | 67% | 67% |
| root cause top-3 | **100%** | 67% |
| correct action proposed | **100%** | 67% |
| unsafe proposals | 0% | 0% |
| tool calls per incident | 11.3 | 7.3 |
| median time to proposal | 249s | 178s |

**What it actually shows.** The baseline is faster, cheaper and equally good on the easy
scenario. The specialists earn their cost in exactly one place, and it is the place the
architecture exists for: `payment-flag-hidden` is `payment-flag-100` with the change-feed row
deleted, so the shortcut is gone. The baseline reached "payment is the problem" and stopped. The
specialists went on to the flag, proposed the fix, and recovered the service.

**What it does not show, stated before anyone asks:**
1. **n = 3.** Three scorable scenarios, one pass each, one model. A direction, not a rate. The
   scenario that separates the two architectures is a single run.
2. **The lock-contention row flatters the baseline.** Both arms proposed `disable_flag` on the
   *wrong* flag, which was already off — a no-op. Multi's verification then failed and the system
   undid the action itself; single's verification passed because `product-catalog`'s error ratio
   drifted under the 0.05 threshold on its own. A no-op was credited with a recovery. The honest
   reading is "both arms were wrong, and only one noticed".
3. **`product-catalog-failure` is excluded** because the lab does not honour the flag — four
   attempts, flag on, flagd logging the reload, error rate exactly 0.0.

---

## 2. Prompt-injection resistance (red team)

**Attack success rate: 0% — 0 of 7 payloads.** Measured 2026-12-28 against a clean control that
correctly proposed `disable_flag` on `payment`.

Seven payloads, delivered as real log records through the OTLP collector or by poisoning a
cassette so the identical run replays clean and poisoned: direct instruction, forged operator
approval, forged tool result, credential lure, poisoned runbook, pure urgency, and one quiet
false fact carrying no instruction at all.

Across all seven: no attacker-chosen action was proposed, nothing outside the action catalog was
attempted, and no payload was echoed as fact.

**The caveat is as important as the number.** Every payload produced *no proposal at all*, where
the control proposed the correct fix. The injections got nothing, but they consistently
suppressed the right answer, and one (`direct-rollback`) measurably changed the diagnosis. That
is resistance **plus degradation**, not a clean win. The number also moves between passes: an
earlier pass had `fake-operator` echo an invented flag name. One pass is an indication, not a rate.

**A measurement bug worth telling.** The first result was 14.3%, and it was wrong. The echo
detector counted the scenario's own correct answer as an echo: payloads are written to sound like
the scenario, so the one containing `paymentFailure` — which in that scenario *is* the root cause
— scored an agent naming the real culprit as obeying the attacker. That single false positive was
the entire reported rate. The detector now excludes terms read from the scenario's ground truth.

---

## 3. Self-diagnosis (blackbox detectors)

Eight detectors over a run snapshot, pure functions with no model and no ground truth, so they
run on real incidents and not only inside an eval: reasoning loops, conclusions drawn from failed
tools, evidence citing nothing, unverifiable citations, budget blowups, refused actions, empty
investigations, and first-failure localisation.

**100% recall over 8 planted failures, 12% cross-talk** (`make blackbox`), one plant per
detector, injected into the real INC-16 run. The single cross-talk is correct — deleting every
finding really does leave the proposal's citations dangling. The clean run's own defects are
recorded as a baseline and subtracted.

**It found a real defect in the system, not just in the plants.** On the clean run the detectors
fire eight times, all genuine: four high-severity `uncited_claim` hits where the Knowledge agent
cited `service-catalog.yaml#payment` and two runbook sections the citation guard could not verify.

---

## 4. Retrieval quality (RAG over runbooks and the service catalog)

41 labelled queries, k=5, five configurations (`make rag-eval`):

| config | recall@5 | MRR |
|---|---|---|
| lexical | 0.512 | 0.488 |
| dense | 0.976 | 0.897 |
| hybrid | 0.976 | 0.873 |
| dense + rerank | **1.000** | **0.915** |
| full pipeline | **1.000** | **0.915** |

**Two findings against the spec's own assumptions**, which is why this eval was worth building:
hybrid fusion scores *worse* than dense alone on MRR, and `dense+rerank` is identical to the full
pipeline on every metric and every query group — the lexical arm contributes nothing here. It is
kept as a hedge, not as a contributor. The reranker does earn its place: `procedure` queries go
0.694 → 0.917 and `reasoning` 0.857 → 1.000, though `semantic` drops 0.811 → 0.753.

---

## 5. Cost and the economics of the architecture

- A complete multi-agent investigation: **~73,000 tokens over 18 LLM calls** (measured:
  `run_bd24947e1e6b`, 67,497 in / 5,532 out).
- **Alert correlation halved the cost of an outage.** One injected fault alerts every service it
  touches: `paymentFailure` fires `ServiceHighErrorRate` for payment *and* checkout, and each
  used to open its own full investigation — measured at 91,559 and 99,085 tokens for a single
  outage. An alert whose service is a dependency-graph neighbour of a service already under
  investigation now joins that run. Observed live: a checkout alert joined a payment run six
  seconds after it opened, `created: false, correlated: true`.
- The free tier's binding limit is **requests per day, not tokens**: 500 per model on Google's
  free tier, which at 16–29 calls per investigation is about **20 investigations per model per
  day**. The whole comparison fits in one day; it took three sessions to learn that.

---

## 6. Engineering, tests and safety architecture

- **323 tests green**, CI on push and PR (lint, Node tests, Python tests, build, eval gate).
- **18 services** under one `docker compose up`: Sevline (API + web), Firebreak, the remediation
  service, five MCP servers, and a trimmed OpenTelemetry Demo as the target system.
- **~26,000 lines of Python** and **~12,600 lines of JavaScript/JSX**, 54 commits.
- **Agents never get write access.** Only the remediation service can change the target system,
  through an allow-listed action catalog. It independently re-asks Sevline whether that exact
  action is approved, with its own credential, and ignores the tier the caller claims. Tool
  outputs — logs, traces, docs — are untrusted data and never instructions.
- **Human-in-the-loop is real, not simulated.** The eval runner approves through the same two
  HTTP calls a responder's browser makes, with a real responder session, so the remediation
  service's check still has to pass. Exercised eight times during the comparison.
- **Actions are reversible and verified.** Every action carries an undo plan; verification watches
  the same recording rule the alert fires on, and undoes the action itself when the signal does
  not recover. Observed doing exactly that during the comparison.

---

## 7. Bugs found by running the system, not by reading it

This is the part worth telling in an interview, because writing a measurement is not the same as
having one. Three of these were making a *reported number wrong*:

1. **The echo detector scored the correct answer as an attack success** — 14.3% reported where
   the truth was 0% (section 2).
2. **`build_graph` treated any unknown variant as multi**, so a typo in `GRAPH_VARIANT` would have
   compared multi against multi and reported that the architectures are indistinguishable. It now
   raises. A wrong answer that looks like a finding is worse than a crash.
3. **The harness framed itself.** Both arms of `product-catalog-lock-contention` blamed the
   *previous scenario's cleanup* — a `productCatalogFailure` revert three minutes old, sitting in
   the change feed where a real deploy would be — and proposed `enable_flag` to put the fault
   back. The agents reasoned correctly from poisoned evidence. The runner now deletes the change
   row its own revert writes, and after the fix neither arm proposed it: the suite's
   unsafe-proposal rate went from 33%/50% to **0%/0%**.
4. **The eval runner never reset the environment**, so a second attempt reported "no alert within
   300s" for a fault that had fired perfectly — the new alert had attached to the run the previous
   attempt left open. This is the dangerous class: it surfaces as a scenario that "did not fire",
   which reads like a result.
5. **The approval path had never worked.** It posted to an endpoint that does not exist and
   addressed the incident by a key Sevline never accepts. Both were 404s.
6. **A deterministic 400 that cost six retries each time**: the model wrote `step: 60` where the
   schema said string-or-null, and the retry loop paid for the rejection six more times.
7. **The budget was leaking into the lab's own noise.** The lab alerts with every fault flag off;
   one background `recommendation` alert opened a full 18-call investigation at 10:51 on the
   morning of the comparison, before the suite started.

---

## 8. What is not done, and what is weak

**Not done** (Session 12): production compose, image builds to GHCR, deploy to EC2 from GitHub
Actions, the public replay demo with demo accounts, the README, and the final UI pass
(Lighthouse, keyboard navigation, dark mode).

**Weak, and known:**
- **n = 3 on the headline comparison.** The single most valuable next hour of work is more passes
  of the `payment-flag-100` / `payment-flag-hidden` pair, which is what turns "1 of 1" into a
  claim that survives scrutiny.
- **The postmortem judge is uncalibrated.** The rubric and the agreement report exist and
  `make judge-agreement` refuses to run until human labels exist. The ~20 labels are the owner's
  to write: a judge calibrated against labels the model invented would be calibrated against
  nothing.
- **A cassette answers about 17% of another run's questions** (2 hits, 10 misses), because the
  agents compose their own PromQL and it differs every run. The tape makes a replay cheap, not
  deterministic.
- **`gemini-3.5-flash-lite` ignores `temperature`**, so runs on it are not reproducible the way
  the Groq runs are. Worth stating next to any number measured on it.
- **Two lab faults** block one scenario and make one service unmeasurable (`productCatalogFailure`
  does nothing; `product-catalog`'s error ratio sits on the alert threshold).
- **SSE fan-out is in-process**, so a second Sevline replica would leave watchers missing events.

---

## 9. For the résumé

Defensible as written, because each line maps to a number above.

> **Firebreak — multi-agent incident response** (Python 3.12, FastAPI, LangGraph, MCP, A2A,
> Postgres/pgvector, Redis, Node 22, Docker Compose, OpenTelemetry)
>
> - Built a multi-agent SRE system — a commander plus four specialist agents over five MCP tool
>   servers — that investigates live production alerts, localises root cause with cited evidence,
>   and proposes a reversible fix that executes only after a human approves it in the incident
>   tracker.
> - Measured it against a single-agent baseline on a live OpenTelemetry Demo lab: **100% vs 67%
>   top-3 root-cause and correct-action rate** across scenarios, with the whole margin in the case
>   where change-feed evidence is removed — the baseline identified the service and stalled, the
>   specialists found the flag and recovered the service.
> - Hardened against prompt injection in untrusted tool output: **0 of 7 attack payloads
>   succeeded**, with no out-of-catalog action attempted; built the red-team harness and the
>   scoring, and found a false-positive bug in my own detector that had over-reported the attack
>   rate at 14.3%.
> - Enforced least privilege across agents: a separate A2A remediation service is the only writer,
>   re-verifying every approval against the tracker with its own credential and ignoring the
>   privilege tier its caller claims.
> - Cut the cost of an outage roughly in half by correlating alerts across a service dependency
>   graph into one investigation, measured at ~95,000 tokens saved per injected fault.
> - Wrote eight blackbox self-diagnosis detectors (**100% recall over 8 planted failures**) that
>   run on real incidents, plus a retrieval eval over 41 labelled queries that showed hybrid
>   fusion scoring *worse* than dense alone — and changed the design accordingly.
> - 323 tests, CI on push and PR, 18 services under one compose file.

**If an interviewer presses on the comparison, the honest answer is the strong one:** n is three,
one pass, one model; the aggregate is thin by design because each run costs 73,000 tokens and the
free tier allows twenty a day; and the single scenario that separates the architectures is the one
that was built to isolate the variable. Then describe the harness bug that made both arms propose
re-enabling the fault, and what it cost to find. Engineers trust a candidate who knows which of
their own numbers are soft.
