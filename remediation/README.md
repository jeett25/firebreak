# remediation

The only process in Firebreak allowed to change the target system. It speaks
[A2A](https://a2a-protocol.org/) and is built on the OpenAI Agents SDK, both deliberately:
see [PROJECT.md §9](../docs/PROJECT.md).

## Why it is a separate service

The investigating agents read attacker-controllable data -- log lines, span attributes, flag
descriptions, runbooks. So they get read-only tools and no write credentials at all. This
service holds the two write paths that exist:

* the flagd file, mounted **read-write** here and read-only everywhere else in the stack;
* the Docker socket, for `restart_service`.

Firebreak can ask it to do things. It cannot make it do things.

## The gate

Every skill runs the same ordered checks and stops at the first failure:

```
policy  ->  rate  ->  approval (asked of Sevline directly)  ->  precondition  ->  effect  ->  change log
```

Three of those are worth stating plainly.

**The tier in a request is ignored.** `policy.yaml` decides the tier, and when the request's
claimed tier differs the result says so. A caller that could name its own tier could name
tier 1 and skip the human.

**Approval is checked with this service's own credential.** It calls `GET /api/actions/:id`
on Sevline and compares the status, the idempotency key, the action type *and* the
parameters. An approved `disable_flag(paymentFailure)` cannot become a
`disable_flag(emitRawPii)` in transit, and an unreachable Sevline is a refusal rather than a
retry -- an action whose approval cannot be confirmed does not run.

**The model never touches the effect.** `narrator.py` is an Agents SDK agent with `tools=[]`,
run *after* a finished result, and its prose lands in a field of its own. No prompt injected
through a log line it is shown can cause anything to happen.

## Skills

| Skill | Changes anything? | What it is for |
|---|---|---|
| `dry_run_action` | never | Reads the real target and returns the tier, preconditions, blast radius, undo plan and the exact verification query. Safe to call before anyone has approved anything, which is what puts real facts on the approval card. |
| `execute_action` | yes | Runs an approved action. Reports `executing` then `executed` to Sevline itself. |
| `verify_action` | yes, on failure | Samples the recovery signal until it has been healthy for several consecutive samples or the window runs out. Undoes the action itself if it never recovers. |
| `undo_action` | yes | Restores the value the execution recorded. Needs no fresh approval, deliberately. |

## Verification

A PromQL query against the same recording rules the alerts fire on
(`service:request_errors:ratio_rate2m`, `service:request_duration_ms:p95_2m`), sampled after a
settle wait. Three things it refuses to do:

* call a signal it could not read "recovered" -- an empty result is `unknown`, because a
  service that has stopped emitting spans looks exactly like one with a zero error ratio;
* count healthy samples cumulatively -- they must be *consecutive*, or a service that dips
  under the threshold once while flapping passes;
* undo on `unknown` -- reverting a change on no evidence is itself a change on no evidence.

## Running it

It is part of the stack:

```sh
make up                 # remediation comes up with everything else, on 127.0.0.1:8100
curl localhost:8100/health | python3 -m json.tool
make card               # the A2A agent card
```

`/health` reports what it can currently *do*: whether the flag file is writable, whether the
Docker socket is there, whether Prometheus and Sevline answer, and which actions its policy
has enabled. One thing is fatal rather than degraded -- a policy file that will not parse
stops the process, because a remediation service that cannot say what it is allowed to do must
not be reachable.

Drive one skill by hand, with the same client the graph uses:

```sh
make a2a SKILL=dry_run_action \
  ACTION='{"action_type":"disable_flag","params":{"flag":"paymentFailure"}}'
```

## Its token

It needs its **own** Sevline service token, separate from Firebreak's:

```sh
make token ARGS="--name remediation"      # then put it in REMEDIATION_SERVICE_TOKEN
```

Two tokens for two processes, so that revoking the agents' access does not also revoke the
ability to check whether a human approved something. Without it, the service starts and
refuses every `execute_action`, saying it cannot confirm an approval.

## Known limits

* **One replica.** The rate limit is counted in this process and the A2A task store is in
  memory, so two replicas would each get the full hourly allowance and neither would see the
  other's tasks. One replica is also the only sane arrangement for a single write mount.
* **`scale_service` and `rollback_deploy` are disabled**, and `policy.yaml` says why: the
  demo's services bind fixed container names and ports, and its images are pinned to one tag
  with no deployment history. The executors would work on a target that supports them; this
  one does not.
* **`enable_flag` is disabled** for a different reason: every flag in the OpenTelemetry Demo
  is a fault injector, so enabling one cannot be a fix.
* **The Docker socket is root on the host.** What bounds it is the allow-list and deny-list in
  `policy.yaml` and the fact that exactly three Docker endpoints are ever called. It is the
  first thing to look at in a review.
