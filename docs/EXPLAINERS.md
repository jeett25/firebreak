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
