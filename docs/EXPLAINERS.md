# Explainers

Short notes on how each component works, written while it is built. Use them for learning and
interview prep. Keep each entry under about 12 lines.

## Format
```
### <Component name> (Session N)
**What it does:** one or two sentences.
**How it works:** the main mechanism, in plain words.
**Why this design:** the trade-off or reason; what would break otherwise.
**Where:** key files.
**See it working:** a command, URL or log line.
**Interview angle:** one question an interviewer might ask, and the short answer.
```

---

<!-- entries go below, newest last -->

### Monorepo with npm workspaces (Session 0)
**What it does:** keeps the web app, the API and their shared rules in one repo with one install.
**How it works:** the root `package.json` lists the package folders. npm links each one into
`node_modules/@sevline/*`, so code imports `@sevline/shared` by name, not by path.
**Why this design:** the API enforces the status rules and the UI uses the same function to
enable buttons. With two copies, they would drift. Importing by name also meant the folder move
needed no import changes, only config that names folders.
**Where:** `package.json`, `packages/shared/src/incident.js`, `eslint.config.js`.
**See it working:** `ls -l node_modules/@sevline` shows links into `apps/` and `packages/`.
**Interview angle:** *Why a monorepo?* A change to a shared rule lands in one commit for both
sides, so the API and UI can't disagree about it.

### Mongo replica set of one (Session 1)
**What it does:** lets Sevline use transactions while running a single database.
**How it works:** Mongo transactions need the replication log (oplog), which only exists in a replica
set. Mongo starts with `--replSet rs0`, and a one-shot container runs `rs.initiate()` and exits. The
API starts only after that container succeeds.
**Why this design:** Session 2 must save an incident change, its timeline event and its webhook
together. Without a transaction, a crash between writes loses part of the audit trail.
**Where:** `infra/docker-compose.yml`, `infra/mongo/init-replica-set.js`.
**See it working:** `docker logs firebreak-mongo-init-1` prints `replica set rs0 is ready`.
**Interview angle:** *Does one node give high availability?* No. It gives transactions only.

### Caddy as the single entry point (Session 1)
**What it does:** routes `/api` to Sevline, `/agent` to Firebreak and the rest to the web app.
**How it works:** `/agent` uses `forward_auth`: Caddy first asks Sevline whether the session is valid
and only then passes the request on.
**Why this design:** the browser sees one origin, so the session cookie works everywhere without
CORS, and Firebreak needs no login code. Internal endpoints such as the alert webhook have no route.
**Where:** `infra/caddy/Caddyfile`.
**See it working:** `curl -i localhost/api/health`, and `curl -i localhost/agent/x` is refused.
**Interview angle:** *What if the auth check is broken?* Any non-2xx answer blocks the request.

### Fault to alert pipeline (Session 1)
**What it does:** turns a broken service into a webhook that Firebreak receives.
**How it works:** a flag breaks a service → its spans carry errors → the collector counts spans into
metrics → Prometheus checks the rules every 15s → Alertmanager groups alerts by name and service →
POST to `/alerts/alertmanager`.
**Why this design:** rules describe symptoms, never causes, so the agents still have to investigate.
The `for:` duration filters blips, at the cost of a slower alert (about 3 minutes on this Mac).
**Where:** `infra/prometheus/`, `infra/otel-demo/otelcol-firebreak.yml`,
`apps/firebreak/src/firebreak/api/alerts.py`.
**See it working:** `make lab`, then `make flag KEY=paymentFailure VALUE=100%` and
`make logs S=firebreak`.
**Interview angle:** *Why did checkout alert too?* It calls payment, so failures spread upstream.
Telling the cause from the knock-on effects is what the agents are for.

### Capability table instead of role checks (Session 2)
**What it does:** decides who may do what, in one table that the API and the UI both read.
**How it works:** `ROLE_CAPABILITIES` maps each role to a list of capabilities. Routes say
`needs('action:decide')`; the middleware asks `can(req.user.role, cap)`. The `agent` role is
simply missing `incident:transition`, `incident:command`, `action:decide` and
`postmortem:write`.
**Why this design:** "agents never get write access" is a safety claim, so it has to be checkable
in one place. With `requireRole('responder')` sprinkled over routes, adding a route means
remembering the rule again; here, forgetting `needs(...)` denies nothing but is visible in one file.
**Where:** `packages/shared/src/roles.js`, `apps/sevline-api/src/middleware/auth.js`,
`apps/sevline-api/src/routes/incidentRoutes.js`.
**See it working:** the agent token gets `FORBIDDEN` on `/transitions`, `/commander` and
`/postmortem`, and 201 on `/findings`.
**Interview angle:** *Why not scopes on the token?* Scopes are stored too, but the role is the
single authority; a token can narrow what an agent may do, never widen it.

### Service tokens (Session 2)
**What it does:** lets Firebreak call the Sevline API without a browser session.
**How it works:** a script generates a random token, stores only its SHA-256 hash against a bot
user whose role is `agent`, and prints the token once. Requests send
`Authorization: Bearer <token>`; the middleware hashes what it receives and looks that up.
**Why this design:** only the hash is stored, so a database dump is not a set of credentials, and
there is no code path that can print an existing token. The bot is a real user, so its work shows
up in the same timeline as a person's, with the same audit trail.
**Where:** `apps/sevline-api/src/models/ServiceToken.js`, `scripts/create-service-token.js`.
**See it working:** `make token`, then
`curl -H "Authorization: Bearer <token>" localhost/api/auth/check` returns 204.
**Interview angle:** *Why not a JWT for the agent too?* A JWT cannot be revoked before it expires.
A token row can be revoked instantly, which matters for the one credential that writes findings.

### One transaction per change (Session 2)
**What it does:** writes an incident or action change, its timeline event and its webhook row
together, or not at all.
**How it works:** `withTransaction` opens a Mongo session, passes it to every write, and hands the
callback an `afterCommit` hook for work that must wait for durability (pushing to SSE). The
replica set from Session 1 is what makes transactions possible.
**Why this design:** the timeline is the audit trail and the webhook is how Firebreak learns about
an approval. A crash between two separate writes would leave a decision with no record of it, or
an approval nobody is told about. `afterCommit` exists so a browser is never shown a change that a
rollback removes.
**Where:** `apps/sevline-api/src/lib/transaction.js`, `src/services/incidentService.js`.
**See it working:** two parallel approvals of the same action produce one 200, one 409 and exactly
one `action_approved` event.
**Interview angle:** *What if Mongo has no replica set?* It logs once and degrades to plain writes,
so a developer's quick `mongod` still works, with the guarantee honestly lost.

### Idempotency: fingerprints and keys (Session 2)
**What it does:** makes repeated agent calls harmless. Forty copies of one alert make one
incident; a retried proposal does not ask a human to approve the same fix twice.
**How it works:** three keys. An incident carries the Alertmanager `alertFingerprint` under a
**unique partial index** scoped to open statuses; an ActionRequest carries a unique
`idempotencyKey`; a finding carries the agent's own `findingId`. Each route looks the key up first
and, if two callers race, catches the duplicate-key error (11000) and returns the winner's row.
**Why this design:** a lookup alone loses the race between two parallel copies of the same alert;
the index is the real guarantee, and the lookup only keeps the common case out of the error log.
`created: true|false` in the response tells the caller which happened.
**Where:** `apps/sevline-api/src/models/Incident.js`, `src/services/{incidentService,actionService}.js`.
**See it working:** three parallel creates with one fingerprint answer `201 200 200`, and the list
holds one incident.
**Interview angle:** *Why partial on open statuses?* The same alert firing next month is a new
incident. Uniqueness only has to hold while the first one is still open.

### Transactional outbox for webhooks (Session 2)
**What it does:** tells Firebreak about an approval without losing the message if Firebreak is down.
**How it works:** the decision writes a `WebhookDelivery` row in its own transaction. A worker polls
for due rows, claims one with an atomic `findOneAndUpdate` (so two API replicas cannot send the
same delivery), POSTs it with
`X-Sevline-Signature: sha256=HMAC(secret, timestamp + "." + body)`, and on failure reschedules with
exponential backoff and full jitter, up to 8 attempts.
**Why this design:** a POST inside the request would make the human's approval fail when Firebreak
is down, which breaks the "Sevline works alone" rule. The timestamp is inside the signed string, so
a captured delivery cannot be replayed with a fresh one; the delivery id lets Firebreak dedupe.
**Where:** `apps/sevline-api/src/services/{outbox,webhookWorker}.js`,
`apps/firebreak/src/firebreak/api/webhooks.py`.
**See it working:** stop Firebreak, reject an action (still 200), watch `attempts` climb in
`db.webhookdeliveries`, start it again and the row turns `delivered`.
**Interview angle:** *Why jitter?* Without it every pending delivery retries in the same instant
the target recovers, and knocks it over again.

### Server-sent events for the timeline (Session 2)
**What it does:** pushes new timeline events and incident changes to the open incident page instead
of making it poll.
**How it works:** one long HTTP response per watcher. Services publish to an in-process emitter in
their `afterCommit` hook; the handler writes each message as `id:`/`event:`/`data:` lines. On a
reconnect the browser sends back the last id it saw as `Last-Event-ID`, and the handler replays
everything newer from the timeline before going live, so a dropped connection loses nothing.
**Why this design:** the stream is one-way, so SSE needs no protocol upgrade and the browser
handles reconnection itself; a WebSocket would be more moving parts for the same result. Only
timeline events set `id:`, because only they can be replayed from the database.
**Where:** `apps/sevline-api/src/lib/{sse,incidentEvents}.js`,
`src/controllers/streamController.js`.
**See it working:** `curl -N -b cookies.txt localhost/api/incidents/<id>/events`, then add a note in
another terminal.
**Interview angle:** *What breaks with two API replicas?* The emitter is per process, so a watcher
on replica A misses a write on replica B until it reconnects. A Mongo change stream or Redis pub/sub
fixes it; one replica does not need it yet.
