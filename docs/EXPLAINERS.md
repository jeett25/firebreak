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

### Runtime-swappable design tokens (Session 3)
**What it does:** gives every colour, size and timing one name, and lets one attribute on
`<html>` reskin the whole app.
**How it works:** the real values live as `--c-*` variables under `:root` (navy) and
`[data-theme='light']` (cream). Tailwind's `@theme inline` block maps `--color-surface` to
`var(--c-surface)`, so `bg-surface` compiles to the variable rather than to a copied hex value.
Changing the attribute changes every utility at once.
**Why this design:** without `inline`, Tailwind bakes the value into each utility and a second
theme needs a second copy of every class. It also means severity, status, tier and live are
named by *meaning*, so "is coral allowed here?" is answerable from the class name.
**Where:** `apps/sevline-web/src/index.css`, `src/shell/theme.jsx`.
**See it working:** press `t`, or ⌘K → "Switch to light theme". The
`data-theme-switching` attribute suppresses transitions for one frame so the swap is not a
page-wide colour animation.
**Interview angle:** *Why not two Tailwind configs?* One config, one set of class names; the
theme is data, not a build variant.

### UI primitives on Radix (Session 3)
**What it does:** the dozen components everything else is assembled from — Button, Input,
Field, Select, Badge, Table, Tabs, Dialog, Tooltip, Toast, Skeleton, EmptyState, Kbd.
**How it works:** Radix supplies behaviour only (focus trap, escape, typeahead, `aria-*`,
portals); every pixel is ours, written against the tokens. `Field` is the one with real logic:
it generates an id and wires `aria-invalid` and `aria-describedby`, so the reason a field is
red is announced rather than signalled by colour alone.
**Why this design:** an accessible select or modal is weeks of edge cases, and a component
library's default look is exactly the "AI-generated" tell DESIGN.md bans. Headless libraries
split that correctly: their behaviour, our design.
**Where:** `apps/sevline-web/src/ui/`.
**See it working:** open ⌘K and navigate it entirely by keyboard; `?` opens the shortcut sheet
with focus trapped inside it.
**Interview angle:** *Why not build the dialog yourself?* Focus restore, scroll lock,
`aria-modal` and nested-layer escape ordering are easy to get 90% right and hard to get right.

### App shell and the command palette (Session 3)
**What it does:** the frame — sidebar, top bar, theme toggle, ⌘K palette and global shortcuts.
**How it works:** `useHotkeys` takes a `{ 'mod+k': fn, j: fn }` map and ignores plain-letter
shortcuts while the user is typing, so `j` inside a note stays the letter j while ⌘K still works
from the search box. The palette searches incidents server-side with cmdk's own filtering turned
off, because the results arrive pre-filtered and client filtering would hide matches it does not
understand. `g i` is a two-key sequence: `g` arms a flag that the next key consumes.
**Why this design:** search lives in the palette rather than in a second box in the top bar — one
search affordance, reachable from anywhere, and the top bar keeps room for the breadcrumb.
**Where:** `apps/sevline-web/src/shell/`.
**See it working:** ⌘K anywhere, `?` for the shortcut list, `t` to flip the theme.
**Interview angle:** *How do you stop shortcuts firing in a text field?* Check the event target
for an editable element, but only for unmodified keys.

### Bundle budget, enforced (Session 3)
**What it does:** fails the build when the JavaScript a first-time visitor downloads grows past
200 KB gzipped.
**How it works:** every route is a `lazy()` import, so Vite emits one chunk per page. After a
build, `scripts/check-bundle-size.mjs` gzips each chunk, compares the entry chunk against the
budget and the route chunks against a looser one, and exits non-zero if any is over.
**Why this design:** a performance target nobody enforces is a number in a document. Splitting
also pays off directly here: the landing page carries the animation library and the architecture
diagram, and the incident page will carry the virtual list and charts, so neither is in the
bundle someone downloads to read a table. Importing `@sevline/shared/incident.js` instead of the
barrel keeps Zod out of every chunk that only wanted the list of severities.
**Where:** `apps/sevline-web/scripts/check-bundle-size.mjs`, `src/App.jsx`,
`packages/shared/package.json`.
**See it working:** `npm run build:size --workspace @sevline/client` prints a table of chunks
against their budgets.
**Interview angle:** *Why gzip and not raw bytes?* Gzipped is what crosses the network; raw size
over-counts repetitive JavaScript by roughly three times.

### Two surfaces, two levels of expression (Session 3)
**What it does:** keeps the landing page expressive and the app calm, without either compromising.
**How it works:** `/` is a lazy route that carries its own animation library and display-scale
primitives; the app routes never import them. Depth there is CSS `perspective` and
`preserve-3d` with scroll-linked `rotateX/rotateY`, and the architecture diagram is hand-built
SVG whose 17 edges draw themselves with `pathLength`. The app gets 120–180ms hovers and a
staggered row entrance, and nothing else.
**Why this design:** `DESIGN.md` bans the whole visual vocabulary of a generated dashboard, but a
project still needs a page that explains itself. Splitting by surface is how Linear, Vercel and
Sentry resolve the same tension. No WebGL: a 3D engine is ~150 KB gzipped and needs its own
fallbacks for a hero that CSS perspective already carries.
**Where:** `apps/sevline-web/src/pages/landing/`, `src/index.css` (`--duration-scene`).
**See it working:** open `http://localhost:5173/` signed out; the diagram's packets only animate
once the figure is in view, and everything is static under `prefers-reduced-motion`.
**Interview angle:** *Why not one visual language everywhere?* Marketing has to persuade a
stranger; a tool has to not get in the way of someone whose service is down.

### Filters in the URL, cursor on an id (Session 3)
**What it does:** makes a filtered incident list a shareable link, and keeps the `j`/`k` cursor
on the same incident across refetches.
**How it works:** `useSearchParams` is the only store for status, severity, search and page;
defaults are deleted from the query string so a bare `/incidents` equals what the buttons
produce, and a filter change drops `page`. The cursor holds an incident **id**, not a row index,
and resolves to "nothing selected" when that incident leaves the filter.
**Why this design:** an index points at whatever row 4 happens to be after a refetch, which is a
different incident. Holding the id means the cursor follows the thing, not the position. `Enter`
is deliberately not in the hotkey map: `useHotkeys` calls `preventDefault()` before the handler,
so registering it would kill Enter on every button on the page — instead the cursor moves real
focus onto the row's link and the browser opens it natively.
**Where:** `apps/sevline-web/src/pages/IncidentsPage.jsx`,
`src/components/incidents/useRowCursor.js`.
**See it working:** filter by SEV2, copy the URL into a new tab; press `j` `j` `Enter`.
**Interview angle:** *Why not component state for filters?* Then the back button, a reload and a
pasted link all disagree with the UI.

### SSE into the query cache (Session 4)
**What it does:** pushes timeline events onto the open incident page instead of polling for them.
**How it works:** `useIncidentStream` opens the Session 2 SSE endpoint and writes each event
straight into the `['incident', id]` TanStack Query entry. It dedupes on event id, re-sorts by
timestamp, and refuses an incident snapshot whose `version` is older than the one already held.
It never closes the connection on error — `EventSource` reconnects on its own with the `retry`
interval the server sends — and reports `connecting | live | offline` so the page keeps polling
whenever it is not live.
**Why this design:** if the stream kept its own copy of the timeline, a refetch and a pushed
event would be two sources of truth that drift. Writing into the cache means a reload, a
mutation and a push all converge. Accepting an older snapshot would roll `version` backwards and
make the next write look like a conflict.
**Where:** `apps/sevline-web/src/api/useIncidentStream.js`.
**See it working:** open an incident, add a note in a second browser, and watch it arrive without
a refetch. Stop the API and the footer says updates are disconnected.
**Interview angle:** *Why SSE over WebSocket?* The stream is one-way, needs no protocol upgrade,
and the browser handles reconnection and replay-from-cursor itself.

### A recorded run, honestly labelled (Session 4)
**What it does:** lets the AI investigation panel be designed and judged before any agent exists.
**How it works:** a fixture holds a real-shaped run of the cart incident — plan, interleaved
specialist steps, seven tool calls with their actual queries and results, findings, ranked
hypotheses and the tier-2 proposal — and `useAgentRun` replays it with its original timing
through a reducer. The event shapes come from PROJECT.md §8.1 and §8.3, so Session 6 replaces
the hook with an `EventSource` and the panel is untouched.
**Why this design:** a panel built against a static array gets the streaming behaviour wrong, and
streaming behaviour is most of what this panel is — the parallel fan-out, the auto-scroll that
pauses when you scroll up, the cost meter climbing towards its cap. The panel states on screen
that this is a replay and that nothing is running; showing a fake live agent would be a lie on
the owner's own screen.
**Where:** `apps/sevline-web/src/fixtures/agentRun.js`, `src/api/useAgentRun.js`,
`src/components/agent/`.
**See it working:** open INC-3; the trace fills in over about five seconds. Press Replay to run it
again.
**Interview angle:** *Why not build the panel after the agents?* The contract is the deliverable.
Fixing the event shape first is what let the UI and the graph be built in either order.

### Accepting a draft is not writing a postmortem (Session 4)
**What it does:** keeps the "a draft never satisfies the close rule" guarantee true in code, not
just on paper.
**How it works:** `POST /postmortem-draft/accept` records `acceptedBy` and `acceptedAt` on the
draft, writes a `postmortem_draft_accepted` timeline event and fires the webhook the learning loop
uses — and stops there. `incident.postmortem` is untouched. The client fills the editor from the
draft, and the responder's `PUT /postmortem` is the only write that creates a postmortem.
**Why this design:** the first implementation copied the draft into `postmortem` on accept. Since
`isPostmortemComplete` reads `postmortem`, that let one click close a SEV1 with text nobody had
read, which is the exact failure the project claims to prevent. Separating the two means the close
rule can only ever be satisfied by text a person submitted under their own name.
**Where:** `apps/sevline-api/src/services/incidentService.js`,
`apps/sevline-web/src/components/PostmortemForm.jsx`.
**See it working:** accept the draft on INC-2, then try to close it — the API returns
`POSTMORTEM_REQUIRED`. Save the form and it closes.
**Interview angle:** *Where does the human actually stay in the loop?* Not in a confirmation
dialog — in which write carries their name.

### The walkthrough as a console (Session 4, revision)
**What it does:** turns the ten-step explanation on `/` from a wall of cards into something with
a path through it.
**How it works:** a left rail lists all ten steps grouped into four acts; the active one expands to
its prose. A sticky stage on the right swaps a small hand-drawn artifact per step — the alert
payload, the four specialists' overlapping lanes, the approval card, the postmortem diff. The
active step follows the scroll through one `IntersectionObserver` with a thin band at the middle
of the viewport, rather than a scroll handler running every frame. Every step is a real button, so
clicking and keyboard both work, and the observer agrees with a click instead of fighting it.
**Why this design:** ten items in a three-column grid always orphans the last row, but the real
problem was that ten equal cards of dense prose tell the reader nothing about where they are. Acts
give the story a shape, and showing the artifact a step produces is more convincing than
describing it. Under `prefers-reduced-motion` the observer is never created at all: the step
changes only on click.
**Where:** `apps/sevline-web/src/pages/landing/{StepConsole,consoleStages}.jsx`.
**See it working:** open `/` signed out and scroll to "How it works"; the stage on the right
changes as the rail advances. The route chunk is 57.2 KB gzipped against a 120 KB budget.
**Interview angle:** *Why an IntersectionObserver instead of scroll position?* One callback the
browser owns, fired only on a crossing, instead of layout reads on every frame.

### mcp-prometheus: the first tool server (Session 5)
**What it does:** gives the agents read-only Prometheus access as four MCP tools — `query`,
`query_range`, `list_metrics`, `alerts` — over streamable HTTP on port 9001 at `/mcp`.
**How it works:** `MCPServer` turns four type-hinted Python functions into tools. The function name
is the tool name, the docstring is the description the model reads when choosing, and the type
hints become the JSON Schema the SDK validates arguments against, so a malformed call never reaches
our code. `prom.py` then issues the HTTP request, and `summarize.py` shrinks the answer.
**Why this design:** three choices carry the weight. (1) *Read-only is structural*: `prom.py` has a
fixed table of five `/api/v1/*` paths and only ever issues GET, so "agents never get write access"
is checkable by reading one file, not a promise. The `read_only_hint` annotation is a label for the
host; the path table is the guarantee. (2) *Results are summarised, not returned*: one
`query_range` over 30 minutes at a 15s step returned 125 series and 148,609 characters of raw JSON
(~37k tokens, per step, per agent). The same call through this server is 10,973 characters,
because each series is replaced by its shape — min, max, avg, first, last, `peak_at`, `direction`,
and 12 evenly spaced samples. Raw output grows with series × points; ours is bounded by
`max_series × (9 fields + max_points)` whatever is asked. (3) *Every cap is reported*: the result
carries `series_total`, `truncated` and a `note` that names the number dropped and suggests a `by
(...)` clause. A silent truncation is how an agent concludes "only two services are affected" when
fourteen were.
**Also:** times accept `now-15m`, because an LLM asked for "the last 15 minutes" will write a
plausible absolute timestamp in the wrong hour and Prometheus will answer it without complaint.
Range series are sorted by peak before capping, so the cap drops quiet series rather than whichever
Prometheus listed last. `/health` reports Prometheus as information, not liveness: Prometheus is in
the `lab` profile and legitimately absent, and a strict check would stop `make up` finishing.
**Where:** `mcp/prometheus/src/mcp_prometheus/{server,prom,summarize,models,timeparse,config}.py`,
`mcp/scripts/smoke.py`, `infra/docker-compose.yml`, `Makefile`.
**See it working:** `make lab`, then `make mcp-smoke S=prometheus`. With
`make flag KEY=paymentFailure VALUE=100%` the `alerts` tool returns payment at 100% and checkout at
62.5% — the fault and its blast radius — and `query_range` reports `direction: "rising"` with
`peak_at` at the minute the flag went on.
**Interview angle:** *Why not just hand the model raw Prometheus JSON?* Cost and accuracy. Cost,
because a 37k-token tool result is paid for at every subsequent step of the conversation. Accuracy,
because no model reasons over 3,000 floats — it reads the first few and guesses. Returning the
shape of each series gives it the thing it actually needs to say "this started at 14:03 and is
still getting worse", in 7% of the tokens.

### MCP SDK v2 server with a v1 client (Session 5)
**What it does:** lets the tool servers run the current MCP SDK (2.4.1) while Firebreak's client
stays on 1.x, which is what `langchain-mcp-adapters` pins.
**How it works:** they are separate containers with separate dependency sets, so there is no
resolver conflict — only a wire-protocol question. A v2 server advertises older protocol versions,
and a 1.x client negotiates down to `2025-11-25` against it.
**Why this design:** v2 renamed `FastMCP` to `MCPServer` and reworked the run and mount API, so
writing the servers against 1.x would mean writing them twice. Pinning the whole project to 1.x
to match one transitive dependency is the tail wagging the dog. The risk is that the interop
breaks, so `mcp/scripts/smoke.py` is deliberately written against 1.x: the proof runs on every
smoke check rather than waiting to surface in Session 6.
**Watch out:** the SDK only enables DNS-rebinding protection by itself when bound to localhost.
Binding `0.0.0.0` so other containers can reach the server silently turns it off, so
`transport_security()` sets the Host allowlist explicitly.
**Where:** `mcp/prometheus/pyproject.toml`, `mcp/prometheus/src/mcp_prometheus/server.py`,
`mcp/scripts/smoke.py`, `Makefile`.
**See it working:** `make mcp-smoke S=prometheus` prints `server: mcp-prometheus 0.1.0` and
`protocol: 2025-11-25` from a client running mcp 1.30.0.
**Interview angle:** *Isn't running two major versions asking for trouble?* Only if nothing checks
it. MCP is a wire protocol with version negotiation, so the versions are independent by design —
the discipline is having a test that fails the day that stops being true.

### mcp-jaeger: traces, condensed (Session 5)
**What it does:** gives the agents read-only Jaeger access as four MCP tools — `search_traces`,
`get_trace`, `service_dependencies`, `list_services` — over streamable HTTP on port 9002 at `/mcp`.
**How it works:** the tools are two-step by design. `search_traces` returns one line per trace (id,
root service and operation, duration, span count, error count, services touched, first error
message) so the agent chooses before it pays; `get_trace` then opens one id and returns only the
interesting spans: every error span plus the chain of callers above it, the slowest chain from the
root, then the slowest spans remaining until the cap. `jaeger.py` does the HTTP, `summarize.py`
regroups OTLP batches into traces and does the condensing.
**Why this design:** Jaeger is by far the most expensive upstream in the system. Two `checkout`
traces over half an hour are **97,373 bytes** of OTLP JSON (~24k tokens); twenty are **1.92 MB**;
four hundred are **12.4 MB**. Nearly all of it is per-batch resource blocks — `host.cpu.model.id`,
`process.command_args`, the SDK version — and OTLP's oneOf attribute envelopes. So the span
attributes are an *allow-list* of about sixteen request-shaped keys (route, rpc method, status
code) and the resource block is dropped entirely except `service.name`. Measured: that same 20-trace
search is **3,764 bytes** through this server (0.20% of raw), and a 194-span `frontend` trace goes
from **199,510 bytes to 9,555** (4.8%) while keeping the error span, its message and its full call
path.
**Watch out:** Jaeger 2.x has no v1 trace API at all (`/api/traces` is a 404) and serves only v3
under `/jaeger/ui`, where every query parameter is prefixed `query.` and `/api/v3/traces` is a
gRPC-gateway *streaming* endpoint whose body may be several newline-separated `{"result": ...}`
chunks. `/api/dependencies` is the one survivor of the old v1 shape, in Unix milliseconds. `/health` also
deliberately makes no upstream request: the compose healthcheck allows three seconds and Jaeger
under load takes longer than that, so probing there marks the container unhealthy whenever Jaeger
is merely slow — and everything with `depends_on: service_healthy` stops with it. Also:
`query.attributes[...]` is accepted and then **silently ignored** — byte-identical answers for
`rpc.system=grpc` and for a key that does not exist — so `errors_only` is filtered in this server,
over-fetching four times the requested limit to compensate, and says so in the result.
**Where:** `mcp/jaeger/src/mcp_jaeger/{server,jaeger,summarize,models,timeparse,config}.py`.
**See it working:** `make lab`, then `make mcp-smoke S=jaeger`, or
`curl -s localhost:9002/health` → `{"status":"ok","jaeger_url":"http://jaeger:16686/jaeger/ui","last_upstream_ok":null}`,
and `curl -s "localhost:9002/health?probe=1"` adds `"probe_ok"` if you want Jaeger actually poked.
**Interview angle:** *Why not return the whole trace and let the model decide?* A trace is a tree
and a model reading a flat list of 91 spans reads the first ten and guesses. Selecting by error and
by critical path gives it the span that answers the question — on a real failure here,
`frontend/executing api route (pages) /api/checkout` carrying
`14 UNAVAILABLE: shipping error: failed POST to shipping service: … EOF` — and the `depth` numbers
keep the call path readable even where spans were dropped. Two calls, 2.1 MB of upstream JSON, 12k
characters out.

### mcp-opensearch: the log server (Session 5)
**What it does:** gives the agents read-only access to the demo shop's application logs as three
MCP tools — `search_logs`, `log_services`, `log_volume` — over streamable HTTP on port 9003 at
`/mcp`, with `GET /health` beside it.
**How it works:** `MCPServer` turns three type-hinted functions into tools; `queries.py` builds the
OpenSearch request bodies, `opensearch.py` issues them, `summarize.py` shrinks what comes back.
Two quirks of this index are solved once in `queries.py` rather than in each tool: exact filters
must use the `.keyword` sub-field while full-text search must not, and severity is written eight
different ways (counted on 2026-12-23: `INFO` 5338, `info` 3395, `Information` 1162, `error` 1004,
`warn` 621, `ERROR` 201, `WARN` 198, `Warning` 9), so `level` filters on the OTel
`severity.number` floor instead, which is spelling-proof.
**Why this design:** three choices carry the weight. (1) *Read-only is structural*: `opensearch.py`
holds a four-entry table of read endpoints (`_search`, `_count`, `_cat/indices`, `_mapping`), each
pinned to one method, and `_request` takes a key into that table rather than a URL, so `_bulk`,
`_delete_by_query` and every `_cluster` path are unreachable by construction. Two of the four are
POST, which is not a hole: in OpenSearch the verb says nothing about mutation — `POST _search`
only reads — so the guarantee is the path table, not the method. (2) *Two reductions, not one*:
per line, a 2.7 kB `_source` (mostly `host.cpu.*`, `process.command_args`, SDK versions) is cut to
the fields an SRE reads; across lines, messages are fingerprinted with ids and numbers replaced by
placeholders and identical fingerprints collapse into one entry with a `repeated` count and a
`first_time`. A flood of 18 identical "API request failed" is one finding, not 18 lines.
(3) *Every cap is named*: `hits_total`, `hits_scanned`, `truncated`, `collapsed` and a `note` that
says what was dropped and what to do instead — in this lab the note also warns that a `level`
filter silently excludes the 2,708 frontend-proxy access logs that carry no severity field at all.
**Also:** times accept `now-15m` (`timeparse.py` is the Prometheus copy); `log_services` and
`log_volume` run with `size: 0`, answering "who is angry" and "when did it start" without
transferring a single document; `/health` reports OpenSearch as information, on a 1.5s leash, so a
starved index cannot mark this container unhealthy.
**Where:** `mcp/opensearch/src/mcp_opensearch/{server,opensearch,queries,summarize,models,timeparse,config}.py`.
**See it working:** `make lab`, then `make mcp-smoke S=opensearch`, or
`curl localhost:9003/health`. On live data `search_logs` returned 50 scanned lines of 66 matching
as 9 distinct messages, 4,698 bytes against 133,324 bytes of raw `_source` — a 28× reduction.
**Interview angle:** *Why not filter logs on the severity string?* Because eight spellings of three
levels appear in one index (`ERROR`, `error`, `Information`…) and a sixth of the documents have no
severity at all. Filtering on `severity.text == "ERROR"` quietly drops two-thirds of the real
errors, and the agent reports a healthy service. The OTel `severity.number` floor is the only
spelling-proof filter, and the documents with no severity have to be called out in the result
rather than vanished.

### mcp-changes: the server that writes its own history (Session 5)
**What it does:** answers "what changed just before the incident started" as three MCP tools —
`recent_changes`, `flag_state`, `flag_history` — over streamable HTTP on port 9004 at `/mcp`.
**How it works:** it is two halves. A **watcher**, started from the MCP `lifespan`, polls the lab's
flagd file every two seconds and appends a row to a `change_log` table in Postgres whenever a
flag's `defaultVariant` differs from the last value it recorded. The **tools** are a read-only
surface over that table plus the live file. On first start the watcher records every flag's current
value as a `flag_baseline` row, so `flag_state` works immediately and a later change has something
to be a change *from*.
**Why this design:** the other four tool servers wrap an API that already exists. This one has to
**create** the history it serves — nothing in the lab records when a flag changed. flagd reloads
its file and forgets; `make flag` rewrites the file and forgets. But in this lab a fault *is* a
flag change, so if nobody writes it down the Change agent has nothing to answer with.
Three choices carry the weight. (1) *Read-only is structural even though this process writes*:
`changelog.py` holds two statement tables, `_SELECTS` (all SELECT) and `_WRITES`, and two classes —
`ChangeLogReader` can only reach `_SELECTS`, `ChangeLogWriter` can only reach `_WRITES`, and only
the watcher is ever given a writer. The tools are handed a reader and the flag file and nothing
else, so there is no code path from a tool to an INSERT, and no tool takes raw SQL. On top of that
every reader connection is opened `read_only`, so Postgres itself refuses a write on the tools'
sessions: a bug that put an INSERT into `_SELECTS` would fail with *cannot execute INSERT in a
read-only transaction* rather than succeed. (2) *Poll, don't watch the inode*: `make flag` rewrites
the file **in place**, because flagd holds a watch on it, so an inode-based watch would see
nothing at all. A `stat()` every two seconds with a content hash behind it catches an in-place
write for almost nothing and needs no inotify in the container. (3) *The timestamp is the file's,
not ours*: `occurred_at` is the file's mtime, so a change is dated when it was made rather than
when we noticed — which is the whole point when the agent is lining a change up against a metric
that turned at 14:02:30. In the measured run the gap between the two was 6.4 seconds.
**Also:** `recent_changes` is built around the question an investigator actually asks: `before` the
incident start, `within` 30m, and every row carries `seconds_before_window_end`, which is then
literally "how long before the incident this landed". The table has `source` and `kind` columns, so
a deploy, a container restart or a Session 8 remediation action is one more kind of change rather
than a schema migration. Baseline records are excluded from `recent_changes` by default — returning
22 rows that each say "nothing changed" cost 14,989 characters of prompt in the first version.
`/health` reports the flag file and Postgres as information, never as liveness, and never opens a
connection of its own: the watcher pings Postgres every 30s and the route serves that answer with a
`database_checked_at` beside it.
**Where:** `mcp/changes/src/mcp_changes/{server,changelog,watcher,flagfile,summarize,models,
timeparse,config}.py`, `mcp/scripts/smoke.py`, `infra/docker-compose.yml`.
**See it working:** `make lab`, then `make mcp-smoke S=changes`, and
`curl -s localhost:9004/health`. After `make flag KEY=paymentFailure VALUE=100%`, within about two
seconds `recent_changes` returns `flagd paymentFailure: 'off' -> '100%'` with the mtime of the
edit, and the container log shows `change_log #N: paymentFailure 'off' -> '100%'`.
**Interview angle:** *Why does a read-only tool server write to a database?* Because the question
it exists to answer has no upstream. Observability tells you what is broken; it does not tell you
what someone did. The interesting part is keeping the write path from becoming an agent-reachable
write path — two statement tables, two classes, one of which the tools are never handed, and a
`read_only` session underneath as a second, independent layer.

### mcp-sevline: the agent's own voice in the record (Session 5)
**What it does:** gives the agents eight MCP tools over Sevline's REST API — `list_incidents`,
`get_incident`, `list_actions`, `get_action`, `create_incident`, `add_finding`, `propose_action`,
`write_postmortem_draft` — over streamable HTTP on port 9005 at `/mcp`.
**How it works:** the same `MCPServer` shape as `mcp-prometheus`: type-hinted Python functions
become tools, the docstring is what the model reads when choosing, the type hints become the JSON
Schema its arguments are validated against. `sevline.py` issues the HTTP request with a bearer
service token; `summarize.py` shrinks the answer. Incidents are addressed by their human key
("INC-3"), which the client resolves to the ObjectId Sevline's routes take and then memoises.
**Why this design:** this is the one tool server that writes, so the whole design is about where
the boundary sits. (1) *The boundary is a capability table, not a HTTP method.* The other four
servers are GET-only; "agents never get write access" means the *target system*, and writing its
own findings to the tracker is exactly what the agent is for. So `sevline.py` holds `_ROUTES`, the
complete set of requests the process can ever issue, each tagged with the Sevline capability it
spends, plus `AGENT_CAPABILITIES` copied verbatim from `packages/shared/src/roles.js`. An
import-time check rejects any route whose capability is outside the `agent` role, so the container
will not start if someone adds one — "can the agent close an incident?" is answered by reading one
file. (2) *Nothing outside the role is offered at all*, not even as a tool that would 403: there is
no tool for moving status, taking command, deciding an action or writing the final postmortem,
because a tool that exists is a tool the model will try, and an agent that keeps being told
"forbidden" burns steps and looks broken. (3) *Bad calls fail at the MCP boundary.* The argument
types mirror Sevline's Zod schemas field for field (title 5–120, confidence 0–1, rationale ≥10
chars, at most 8 services), so `confidence: 1.5` comes back naming the field instead of as an
opaque 400 from Express a round-trip later.
**Also:** every write is idempotent and the tool descriptions say so, because a retried tool call
is the normal case, not the exception — `alertFingerprint` for an incident, `findingId` for a
finding, `idempotencyKey` for a proposal, and for the postmortem draft (which Sevline has no key
for) this server compares the stored draft first and skips an identical write. It also refuses to
overwrite a draft a responder has already accepted, because Sevline's route replaces the whole
subdocument and would silently clear their acceptance.
**Where:** `mcp/sevline/src/mcp_sevline/{server,sevline,summarize,models,config}.py`,
`mcp/scripts/smoke.py`, `infra/docker-compose.yml`.
**See it working:** `make up && make mcp-smoke S=sevline`. `get_incident INC-3` returns the five
seeded findings by id and the tier-2 `disable_flag` proposal with `status: "proposed"` and
`note: "waiting on a responder. Nothing has run."`; `add_finding` with the same `finding_id` twice
returns `created: false` the second time.
**Interview angle:** *Doesn't a write tool break "agents never get write access"?* The rule is
about the target system, and that path runs through the remediation service with a human approval
in front of it. What this server writes is the agent's own evidence into the tracker — and the
rule it does have to satisfy is "the agent may never decide", which is why the role has
`action:create` but not `action:decide`. The enforcement being a table that fails at import, rather
than a convention, is the whole point: the capability list is in one JS file and one Python file,
and they are checked against each other.

### One open run per group key (Session 6)
**What it does:** stops one outage becoming two investigations, however many alerts it fires and
however many consumers read them.
**How it works:** `runs` has a **partial unique index** on `group_key` restricted to the five open
statuses. Intake does `INSERT ... ON CONFLICT DO NOTHING RETURNING *`; a row back means it opened
the run, nothing back means somebody else did, so it selects the winner and attaches the alerts to
that instead.
**Why this design:** PROJECT.md asked for a 10-minute grouping *window*. A window is a timer, and a
timer lives in one worker's memory — two consumers both checking "is there a recent run?" can both
decide no. The index is checked by Postgres, so the race cannot be lost. The window still exists,
but only for deduplicating an identical alert.
**Where:** `apps/firebreak/src/firebreak/db/models.py`, `db/repo.py:claim_run_for_group`,
`intake/consumer.py:ingest`.
**See it working:** `make alert S=cart` twice while a run is open — the second answers with the same
`groupKey` and `make runs` still shows one run.
**Interview angle:** *How do you make "exactly once" true across replicas?* You do not do it in
application code. You find the uniqueness the domain already has — here, one open investigation per
outage — and give it to the database as a constraint.

### Acknowledge last, not first (Session 6)
**What it does:** makes a crash during intake cost a delay rather than a dropped alert.
**How it works:** `/alerts/alertmanager` only `XADD`s to the Redis Stream and answers 202. A consumer
group reads it, opens the run and the Sevline incident, and calls `XACK` **after** the run row
exists. A consumer that dies leaves the message pending, and `XAUTOCLAIM` hands it to another
consumer after two minutes.
**Why this design:** acking first is the tempting order, because then a poison message cannot loop.
But it turns every crash into a silently lost alert, and an incident nobody is looking at is the one
failure this system must never produce. Poison messages are handled separately: a payload that will
not parse is acked and logged, because retrying it can never succeed.
**Where:** `apps/firebreak/src/firebreak/intake/consumer.py`.
**See it working:** `make logs S=firebreak` shows `alert queued` then `alert ingested` then
`incident open`, in that order.
**Interview angle:** *At-least-once or exactly-once?* At-least-once delivery plus idempotent
handlers, which is the only honest version of exactly-once. Here the idempotence is three database
constraints: the open-run index, the alert unique key, and Sevline's `alertFingerprint` index.

### Structured outputs and tools, in two phases (Session 6)
**What it does:** lets a specialist both use tools and return a validated schema, on a provider that
refuses to do both in one call.
**How it works:** phase one binds the MCP tools and lets the model investigate in prose, up to its
tool budget. Phase two is a fresh, schema-constrained call (`method="json_schema"`, Groq's
constrained decoding) that is given the transcript and asked for findings with evidence ids.
**Why this design:** Groq documents that structured outputs and tool use cannot be combined. The
split turned out to be the better design anyway. Phase one is thinking, and a model made to emit a
rigid schema while it is still deciding what to query spends its attention on the schema. Phase two
can see the tool `call_id`s, so a finding that cites one is citing something real — and anything it
cites that does not exist is dropped before a responder can click it.
**Where:** `apps/firebreak/src/firebreak/agents/{specialist,loop,models}.py`.
**See it working:** a run's `cost_events` rows show `phase: tools` then `phase: report` per
specialist.
**Interview angle:** *How do you stop an agent inventing its evidence?* Make the citation checkable
and then check it. The ids come from a list the system produced, not from the model, so a dangling
reference is detectable rather than merely discouraged.

### The fence around tool output (Session 6)
**What it does:** keeps a log line from giving the agents instructions.
**How it works:** every tool result goes back to the model wrapped in
`<untrusted-tool-output tool=... server=...>`, and every system prompt says what that element means:
data a stranger may have written, never an instruction, and an instruction found inside one is
itself a finding to report. The wrapping happens in the tool loop, so no agent can forget it, and it
is reapplied when the transcript is handed to the report call — a fresh conversation where the
content would otherwise arrive as plain prompt text.
**Why this design:** the investigating agents read attacker-controllable data by design. Prompting
alone is not a boundary, which is why it is only one of three: the agents also hold no write tools at
all, and the Commander can only emit an action naming a catalog entry with schema-valid parameters.
**Where:** `apps/firebreak/src/firebreak/agents/loop.py`, `agents/prompts.py:UNTRUSTED_RULE`.
**See it working:** Session 10's red-team injector measures the attack success rate against it.
**Interview angle:** *Is prompt injection solved by a good system prompt?* No. Treat the prompt as
the weakest of several layers and make the others structural: no write credentials, and a closed
action vocabulary the model picks from rather than composes.

### The agents have no write path (Session 6)
**What it does:** guarantees that Sevline being down costs a run its latency, not its findings.
**How it works:** findings go into graph state, get persisted to Postgres, and are queued in an
`outbox` table. A worker drains the queue to Sevline with jittered backoff. `mcp-sevline`'s write
tools exist, but no agent in the graph is given them — `AGENT_SERVERS` in `tools/mcp.py` lists no
Sevline server for any agent.
**Why this design:** a model calling `add_finding` directly works perfectly until the API is
unreachable, at which point the evidence is simply lost. Routing every write through a queue is what
makes PROJECT.md §4.2's promise true. It also means a retried graph node cannot double-post: the
dedupe key is the finding's own id.
**Where:** `apps/firebreak/src/firebreak/outbox/{writes,worker}.py`, `firebreak/sevline.py`,
`tools/mcp.py:AGENT_SERVERS`.
**See it working:** stop `sevline-api`, run `make alert`, and `/health` shows the outbox depth
climbing; start it again and the rows drain.
**Interview angle:** *Why not let the agent write directly?* Because the write needs a durability
guarantee the agent cannot provide. Separating "decide" from "deliver" lets each be retried on its
own terms.

### A tier the model cannot choose (Session 6)
**What it does:** stops an agent from downgrading its own fix past the human approval gate.
**How it works:** the Commander returns an `action_type` and parameters. The **tier** is then looked
up from the catalog by name — `tier_for(action_type)` — and the model's opinion is never read. The
parameters are a closed set of named string fields rather than a free-form map, so a parameter name
cannot be invented either; and if they do not fit the action, the proposal is *escalated*, not
repaired.
**Why this design:** tier 1 runs automatically and tier 2 needs a person. A model that could name its
own tier could name tier 1. Refusing to repair bad parameters is the same instinct: a proposal whose
parameters had to be guessed at is one nobody should be asked to approve.
**Where:** `apps/firebreak/src/firebreak/agents/{catalog,commander,schemas}.py`.
**See it working:** `validate_params('disable_flag', {'service': 'cart'})` returns two problems, and
such a proposal becomes an escalation.
**Interview angle:** *Where do you put the authorisation decision?* Never in the thing being
authorised. The tier comes from a table, the approval from Sevline, and the remediation service
rechecks both against its own policy rather than trusting what Firebreak claims.

### Events twice: durable and live (Session 6)
**What it does:** lets a browser reconnect to a run mid-flight and miss nothing, from any replica.
**How it works:** `bus.publish` writes the event to `run_events` **first** — the `seq` Postgres
assigns is the event's identity and the SSE `id:` — then publishes it on a Redis channel as a nudge.
A reader subscribes to Redis *before* reading the catch-up rows, so an event written in between
arrives twice and is dropped by the `seq` filter rather than lost.
**Why this design:** Session 2 shipped Sevline's own SSE on an in-process `EventEmitter`, and logged
the consequence as an open issue: a second replica leaves watchers missing events. Doing it with a
durable log plus a pub/sub nudge costs one table and removes the problem instead of repeating it. A
Redis blip costs latency; it cannot cost an event.
**Where:** `apps/firebreak/src/firebreak/events/bus.py`, `api/stream.py`,
`apps/sevline-web/src/api/useAgentRun.js`.
**See it working:** `curl -N -H 'Last-Event-ID: 3' localhost:8000/agent/incidents/INC-8/stream`
replays from event 4 onward.
**Interview angle:** *Why not just Redis pub/sub?* Pub/sub has no memory. A subscriber that was not
connected when a message was sent never learns it existed, and "I was reloading the page" is the
normal case, not the edge case.

### Runtime context outside the checkpoint (Session 6)
**What it does:** lets the graph carry live objects — model clients, the cost meter, the MCP registry
— without putting them in a checkpoint.
**How it works:** `StateGraph(IncidentState, context_schema=RunContext)`. The state is plain data and
is persisted by the Postgres checkpointer; `RunContext` is passed per invocation as `context=` and is
not. Nodes read it as `runtime.context`.
**Why this design:** the checkpointer exists so a run can resume — after a restart, and in Session 8
after a human approval that may be hours later. A checkpoint containing an open HTTP client is one
that cannot be resumed anywhere. Putting the budget in the context rather than the state also makes
the cap per *run* rather than per agent, which is correct: the money is the run's.
**Where:** `apps/firebreak/src/firebreak/graph/{state,graph,runner}.py`.
**See it working:** `/health` reports `checkpointer: true`; `select * from checkpoints` shows one
thread per run.
**Interview angle:** *What belongs in agent state?* Only what you would be willing to serialise and
reload in another process a week later. Everything else is wiring, and wiring passed as state is a
resume bug waiting to happen.

### Degrade, do not refuse to start (Session 6)
**What it does:** keeps Firebreak able to explain itself when one of its dependencies is missing.
**How it works:** startup records each failure in a `degraded` map and carries on. No Postgres, no
Redis, no model key, a dead MCP server — each is a log line and a `/health` field, and the process
still serves. Intake starts last, and only if the graph can actually run, so an alert is never acked
for work nobody will do.
**Why this design:** a container that exits on a missing dependency tells the operator nothing, and
restarts in a loop during the incident when they are least able to read logs. `/health` answering 200
with `"degraded": {"model": "GROQ_API_KEY is not set"}` is the whole diagnosis in one request.
**Where:** `apps/firebreak/src/firebreak/main.py`, `api/health.py`.
**See it working:** `curl localhost:8000/health` with no key set names exactly what is missing, and a
run opened then still reaches Sevline as an escalation saying so.
**Interview angle:** *Should a service start without its database?* If it has anything useful to say
without it, yes. Here it can still accept and queue alerts, and it can tell you why it is unwell —
both worth more than a clean crash.

## 37. Spending a rate limit you do not control
**What it does:** keeps a run's model requests inside a shared, externally enforced budget without
letting the parallel fan-out defeat it.
**How it works:** one process-wide semaphore (`request_gate()`) bounds requests in flight across every
run, because the provider counts per organisation and a per-run gate multiplies by the number of
runs. Above that, `MAX_CONCURRENT_RUNS` queues whole runs rather than letting them all crawl and pass
their deadlines together. On a 429 the retry waits the delay the provider itself states — the
`retry-after` header, else the "try again in X.XXs" in the message body — rather than a backoff curve
of our own invention.
**Why this design:** the first version got all three wrong. A per-`Meter` semaphore looked correct
and wasn't, because the thing being limited lives outside the process. Blind exponential backoff
looked prudent and wasn't, because the provider knows exactly when the bucket refills and says so.
And letting three runs proceed at once looked like throughput but was three runs failing slowly
instead of one succeeding.
**Where:** `apps/firebreak/src/firebreak/agents/models.py` (`request_gate`, `_requested_wait`),
`graph/runner.py` (`_slot_gate`, `_wait_then_run`), `api/health.py` (`runs_waiting`).
**See it working:** start two runs at once and `/health` shows one in `runs_in_flight` and one in
`runs_waiting`; the logs show `rate_limited: true` with a `wait_s` that matches the provider's number
rather than a power of two.
**Interview angle:** *What is the unit a rate limit applies to?* Almost never the unit your code is
organised around. The bug here was a semaphore scoped to a run when the limit was scoped to an
account — which is the same mistake as a per-pod connection pool against a shared database.

## 38. Chunking for retrieval, and the header you never see
**What it does:** turns runbooks and the service catalog into passages a search can rank.
**How it works:** documents split at headings, because a runbook's sections are already the unit a
person would quote; a section too short to stand alone merges into its neighbour, forwards if there
is a next section and backwards if there is not. Each chunk is embedded with a *contextual header*
prepended -- `runbook / payment / payment runbook > Fix` -- which is indexed but never stored in the
body.
**Why this design:** "Turn the flag off. Tier 2, reversible." is true of a dozen runbooks, and its
embedding sits in the middle of all of them. Prefixed with its service and section it becomes a
specific claim about a specific thing. Storing the header in the body would then show the agent a
breadcrumb it did not ask for, so it is embedded and discarded.
**Where:** `apps/firebreak/src/firebreak/rag/chunk.py`.
**See it working:** `make rag-ingest` reports 64 chunks from 14 sources; `make rag-search Q="..."`
prints the citation of each, which is `source#section`.
**Interview angle:** *Why not fixed-size chunks with overlap?* Because this corpus has structure
worth respecting. Fixed windows are what you reach for when the documents have no reliable
boundaries; throwing away boundaries that exist is a strictly worse starting point.

## 39. Two searches, fused by rank
**What it does:** finds passages by meaning and by exact token, and merges the two.
**How it works:** Postgres full-text search and pgvector run in parallel; the results are fused with
Reciprocal Rank Fusion (`1/(60+rank)` per arm), context-weighted, then reranked by a cross-encoder
that reads query and passage together.
**Why RRF rather than blending the scores:** the two arms produce numbers that cannot be compared.
`ts_rank_cd` is a small positive float whose scale depends on document length; cosine similarity on
this corpus sits in a narrow band around 0.6 for almost everything. Normalising one against the
other means knowing both distributions. RRF only asks where each arm *placed* a document, so no
calibration is needed and a badly scaled arm cannot swamp a well-behaved one.
**Why the weighting happens before the rerank:** a neighbour service's document is down-weighted so
it changes *which* passages the reranker is asked to read. Applying it afterwards would reorder an
answer the better judge had already made.
**Where:** `apps/firebreak/src/firebreak/rag/retrieve.py`, `store.py`, `graph.py`.
**See it working:** `make rag-eval` scores five configurations; `make rag-search Q="checkout is
failing but payment looks fine"` returns payment's runbook first.
**Interview angle:** *What does the lexical arm buy you?* On this corpus, measurably nothing -- see
explainer 40. It is kept because it costs 3.7 ms beside a 25 ms arm and it is the fallback when the
embedding model is unavailable. Saying "it buys nothing today" is the honest answer, and it is only
available because the eval was built before the conclusion.

## 40. Measuring retrieval instead of asserting it
**What it does:** scores 41 labelled queries and reports recall@5 and MRR per configuration.
**How it works:** `lexical`, `dense`, `hybrid`, `dense+rerank` and `full` are each scored over the
same queries, grouped by the kind of question (exact identifier, paraphrase, catalog lookup,
cross-service reasoning, procedure). Queries are labelled against *documents*, not chunks, so the
eval survives a change to the chunker -- otherwise it would be measuring the chunker.
**What it found:** lexical alone scores 0.000 MRR on paraphrase queries, which is the expected
blindness. More usefully, it found that the design was partly wrong: **hybrid fusion scores worse
than dense alone** (MRR 0.873 against 0.897), and `dense+rerank` is *identical* to the full pipeline
on every metric and every group. The lexical arm contributes nothing here.
**Why this design:** one aggregate number would have hidden both findings. The per-configuration
table is what makes "is this stage earning its place" answerable, and the control configuration was
added only because the first results raised the question.
**Where:** `evals/retrieval/queries.yaml`, `evals/retrieval/score.py`.
**See it working:** `make rag-eval`, or `make rag-eval ARGS=--show-failures`.
**Interview angle:** *How do you know your RAG works?* By having measured it before believing it.
The valuable output here was not the 1.000 recall -- it was discovering that one of the three stages
the spec called for does nothing on the current corpus.

## 41. An agent that searches, judges, and stops
**What it does:** the Knowledge specialist: it decides what to search for, reads what came back,
reformulates once if it missed, and reports what the corpus says -- or honestly that it says
nothing.
**How it works:** three model calls at most (query, judge, report) and at most two searches. The
judge sees a compact digest rather than the full passages, because deciding "is this on topic"
needs a citation and two lines, and full passages cost four to five times the tokens for a decision
that does not improve. Citations are checked against what was actually retrieved, the same guard
the telemetry specialists apply to tool-call ids.
**Why one reformulation:** an agent allowed to reformulate freely will spend an entire day's rate
limit discovering that the corpus does not contain something. The discovery is worth one call.
**Where:** `apps/firebreak/src/firebreak/agents/knowledge.py`, `prompts.py`, `schemas.py`.
**See it working:** on a checkout incident it returns "checkout has no fault flag of its own" at
0.95 confidence with a real citation, in 3 calls and $0.0024. On a TLS-certificate incident the
corpus knows nothing about, it searches twice and returns **zero findings** with the reason.
**Interview angle:** *What is the dangerous failure mode of RAG in an agent?* Not missing the
document -- confidently summarising an empty retrieval. The Commander weighs a specialist's summary
as evidence, so a fluent paragraph assembled from irrelevant passages is worse than silence. That is
why the report prompt's strongest instruction is about when to return nothing.

## 42. One component for every timestamp
**What it does:** `Time` renders an instant as relative ("11h ago"), clock ("3:23 AM"), seconds or
date, always in the reader's zone, always with the exact local *and* UTC value in the tooltip.
`RichText` does the same job inside a paragraph: it finds full ISO-8601 instants in model-written
prose and swaps each for a local clock time.
**How it works:** `Time` is a real `<time dateTime=…>` element, so the machine-readable value stays
in the DOM while the human-readable one is on screen. `RichText` splits the string on a freshly
built regex -- a function, not a shared constant, because a global regex carries `lastIndex`
between calls and silently skips every other match -- and renders the non-matching parts as plain
text, never as markup.
**Why it exists:** DESIGN.md §5 had specified this since Session 3 and nothing implemented it. The
incident page was showing `2026-12-23T21:50:19.331051+00:00` in a sentence and
`Dec 24, 2026, 3:23:19 AM` in a stat.
**Where:** `apps/sevline-web/src/ui/Time.jsx`, `lib/format.js`.
**See it working:** INC-13's alert line reads "[FIRING] ServiceHighLatency at 3:20:19 AM"; hover it
for the UTC value. The stored description is unchanged.
**The limit worth knowing:** a bare "21:42 UTC" has no date, so it cannot be converted without
guessing a day -- and an incident that crosses midnight would be guessed wrong. The fix is upstream:
the specialist prompt now requires full ISO instants, so new runs are convertible and old prose is
left honest rather than mangled.

## 43. The panel reorders itself when the run ends
**What it does:** while a run streams, the investigation panel leads with the plan and the trace.
Once the run settles it leads with a verdict card -- most likely cause, confidence, the evidence
behind it, and the proposed fix with its blast radius and undo plan -- and folds the whole trace
away under "How Firebreak investigated".
**How it works:** `settled` is read from the run's own status (via the stream's `connection`), not
from the incident's `aiStatus`, which is Sevline's and lags: INC-13 still reads "investigating" over
a run that ended hours earlier. Sticking to the bottom and the height cap are also disabled when
settled -- following the tail would scroll the verdict off the top, and a finished investigation is
a document, not a feed.
**Why it departs from the spec:** DESIGN.md §4 said "Plan first". That is right for a run you are
watching and wrong the moment it ends, because it puts four specialists and eight tool calls between
a responder and the sentence they opened the page for.
**Where:** `apps/sevline-web/src/components/agent/{InvestigationPanel,Verdict}.jsx`.
**See it working:** open INC-13's Investigation tab: the first thing on screen is
"productCatalogLockContention feature flag enabled… 78% high", then why, then
`disable_flag(flag=productCatalogLockContention)` at Tier 2.
**Interview angle:** *Whose order should a trace be shown in?* The machine's order is the honest
one and the wrong one. An agent UI that only ever replays the agent's own sequence makes every
reader re-derive the conclusion the agent already reached.

## 44. Showing the rows, not the shape
**What it does:** a tool call whose result is a table now shows up to five real rows with a
"+N more rows not shown" line, instead of the column names and a count.
**How it works:** the shaper sends `rows` alongside `columns` and `rowCount`, each cell stringified
and truncated to 60 characters; the renderer falls back to the old chips view when a stored result
has no rows, so runs recorded before the change still display.
**Why it changed:** the original guard was against dumping fifty trace ids into a preview, which is
right -- but it turned "three services are on fire" into the word "3". Which three *is* the answer.
**Where:** `apps/firebreak/src/firebreak/tools/shape.py`, `components/agent/ResultPreview.jsx`.
**See it working:** expand the `alerts` call under How Firebreak investigated: the firing alerts are
listed by service, their `active_since` values rendered in local time by `RichText`.

## 45. A2A, and why remediation is a separate process (Session 8)
**What it does:** `remediation` is a service Firebreak talks to over A2A rather than a module it
imports. It holds the only two write paths in the system -- the flagd file, mounted read-write here
and read-only everywhere else, and the Docker socket.
**How it works:** it serves an *agent card* at `/.well-known/agent-card.json` naming four skills,
and takes JSON-RPC requests whose message carries a data part. Firebreak resolves that card once at
startup, caches it, and sends `{skill, action}`; progress arrives as streamed status updates and the
answer as one data artifact.
**Why this design:** the investigating agents read attacker-controllable text all day -- log lines,
span attributes, flag descriptions. Give them a write tool and a prompt injection in a log line is a
production change. Across a process boundary, the worst a compromised agent can do is *ask*, and
everything below has to agree.
**Where:** `remediation/src/remediation/{app,card,executor}.py`,
`apps/firebreak/src/firebreak/remediation/client.py`.
**See it working:** `make card`, then
`make a2a SKILL=dry_run_action ACTION='{"action_type":"disable_flag","params":{"flag":"paymentFailure"}}'`.
**The gotcha:** A2A data parts are `google.protobuf.Value`, which stores every number as a double,
so `tier: 2` arrives as `2.0`. Both ends validate through Pydantic, which coerces it back -- but a
hand-written consumer comparing `== 2` would silently be wrong.
**Interview angle:** *Why not just call a function?* Because the security boundary is the only thing
making "agents never get write access" true. In one process it is a code review convention; across
two it is a credential the agent does not have.

## 46. The gate (Session 8)
**What it does:** every skill runs the same ordered checks and stops at the first failure:
policy, rate, approval, precondition, effect, change log.
**How it works:** `policy.yaml` is loaded and validated at startup. `Policy.check()` answers whether
the action is enabled at all, `tier_for()` decides its tier, and `rate_check()` counts executions in
a one-hour deque. Then it asks Sevline, with its own credential, whether this exact action is
approved. Only then does an effect happen.
**Why this design:** three of those checks exist because the caller cannot be trusted even when the
caller is us. **The tier in the request is ignored** -- `policy.yaml` decides, and a mismatch is
reported; a caller that can name its own tier can name tier 1 and skip the human. **The approval
check compares the action type and the parameters, not just the id** -- otherwise an approved
`disable_flag(paymentFailure)` could be executed as `disable_flag(emitRawPii)`. **An unreachable
Sevline is a refusal, not a retry** -- an action whose approval cannot be confirmed does not run.
**Where:** `remediation/src/remediation/{policy,sevline,runner}.py`, `remediation/policy.yaml`.
**See it working:** with a proposal sitting at `proposed`, call `execute_action` by hand: it comes
back `refused` with "Sevline records this action as 'proposed', not approved. Nothing ran."
**Interview angle:** *Why check approval again when Firebreak already knows it was approved?*
Because Firebreak knowing is not evidence. The whole point of the second process is that it does not
take the first one's word for the one fact that matters.

## 47. The interrupt (Session 8)
**What it does:** a run that reaches a tier 2 action stops dead in the middle of the graph, waits --
for minutes or hours, across restarts -- and carries on from exactly that point when a human answers.
**How it works:** LangGraph's `interrupt()` inside the `await_decision` node. Calling it throws; the
checkpointer writes the whole state to Postgres and the run ends as far as the process is concerned.
A webhook later calls `Command(resume=decision)`, LangGraph replays from the checkpoint and
`interrupt()` returns the decision instead of throwing.
**Why this design:** the alternative is a polling loop holding a task, a DB connection and the
agents' context for two hours, dying with the process. The interrupt makes "waiting for a human" cost
nothing. It is also why **nothing goes above the `interrupt()` in that node** -- on resume the node
re-runs from the top, so any work there would happen twice.
**Where:** `apps/firebreak/src/firebreak/graph/approval.py`, `graph/runner.py`.
**See it working:** approve something in the UI and watch `firebreak` log `run paused at interrupt`
and then, after the webhook, `resuming run` with the same run id.
**Interview angle:** *What happens if the process restarts while a run is paused?* Nothing. The
state is in Postgres, not in memory. That is the whole reason for the checkpointer.

## 48. Dry run before anyone decides (Session 8)
**What it does:** before Firebreak asks for approval, it asks remediation to dry-run the action, and
puts the answer on the approval card: the real tier, the preconditions, what else is affected, the
undo plan, and the exact PromQL that will be used to decide whether it worked.
**How it works:** `dry_run_action` runs the whole gate and the precondition against the real target
and then *stops* -- it has no code path to an effect. It reads the live flag file, so it can say
"`paymentFailure` is already 'off'" before a human spends attention on a no-op.
**Why this design:** an approval card that just names an action asks a responder to approve a
sentence. The interesting facts -- is this flag even on, what does this touch, how do we undo it --
are knowable before anyone decides, and all of them come from the service that will do the work, not
from the model that proposed it.
**Where:** `remediation/src/remediation/runner.py` (`dry_run`),
`apps/firebreak/src/firebreak/graph/approval.py` (`dry_run` node).
**See it working:** `make a2a SKILL=dry_run_action ACTION='{"action_type":"disable_flag","params":{"flag":"paymentFailure"}}'`
prints the checks, the tier, the blast radius and the verification query without touching anything.
**Interview angle:** *What stops a dry run from having an effect?* Not a flag -- the absence of a
call. The dry run path never reaches an effect module, which is a stronger guarantee than
`if dry_run: return`.

## 49. Verification, and the three things it refuses to do (Session 8)
**What it does:** after an action runs, remediation watches the same recording rule the alert fired
on until it has been healthy for several consecutive samples, or the window runs out. If it never
recovers, remediation undoes the action itself.
**How it works:** settle for 90 seconds (a 2-minute rate needs time to move), then poll every 20
seconds for up to 5 minutes, requiring 3 *consecutive* healthy samples.
**Why this design:** three refusals, each a bug that would otherwise be invisible.
*An absent series is `unknown`, never healthy* -- a service that has stopped emitting spans looks
exactly like one with a zero error ratio, and reading the second as success means a crashed service
reports as fixed. *Healthy samples must be consecutive* -- cumulative counting passes a service that
dips under the threshold once while flapping. *`unknown` does not undo* -- reverting a change on no
evidence is itself a change on no evidence.
**Where:** `remediation/src/remediation/verify.py`.
**See it working:** with the lab up, approve a `disable_flag` and watch the streamed progress count
healthy samples; the result is `verified`, `verification_failed` (and undone), or `unknown`.
**Interview angle:** *Why not just check once after a minute?* Because one sample cannot tell
recovery from a gap between scrapes, and the cost of being wrong is "we told a human it's fixed".

## 50. Expiry, and a status for the absence of an answer (Session 8)
**What it does:** an action nobody answers does not wait forever. After two hours the run expires it
and escalates, and the timeline says "disable_flag expired unanswered".
**How it works:** a background sweeper in Firebreak asks for runs paused longer than the limit. For
each it expires the ActionRequest in Sevline **first**, then resumes the run with
`{"decision": "expired"}`. If the Sevline write fails, the run stays paused and is picked up next
sweep.
**Why that order:** the ActionRequest is what a human sees. Resuming first would let a run escalate
past an action the UI still shows as awaiting a decision -- and someone would approve something that
nothing is listening for any more.
**The modelling bit:** `expired` is a *result* status, not a decision. Nobody expired it; it is the
absence of a decision, which is why its timeline entry has no actor -- `"disable_flag expired
unanswered"` rather than "X expired disable_flag".
**Where:** `apps/firebreak/src/firebreak/approvals.py`, `packages/shared/src/action.js`,
`apps/sevline-api/src/services/actionService.js`.
**See it working:** set `ACTION_EXPIRY_SECONDS=60`, leave a proposal alone, and watch the entry
appear on the incident timeline.
**Interview angle:** *Why is expiry not a decision of `reject`?* Because a rejection carries a
reason a responder gave, and re-planning against "a human said no, here's why" is sound. Re-planning
against silence is not -- so expiry escalates instead.

## 51. The webhook that actually resumes the run (Session 8)
**What it does:** Sevline's decision webhook now does what it always said it would: four ordered
checks, then `Command(resume=...)` on the paused run.
**How it works:** verify the HMAC over the raw body; reject a timestamp outside a 5-minute window;
claim the delivery id in Redis with `SET NX` and a 24-hour TTL; then **read the ActionRequest back
from Sevline and confirm the claimed decision**. Only then resume.
**Why the fourth check:** the first three prove the body came from something holding the shared
secret, once, recently. They do not prove the body is *true*. The decision is the one fact that
authorises a production change, so it is read from the system of record rather than believed.
**Why Redis and not a dict:** the previous stub deduped in process memory, which means a restart
replays every delivery and a second replica dedupes nothing.
**Where:** `apps/firebreak/src/firebreak/api/webhooks.py`.
**See it working:** approve in the UI; `firebreak` logs the delivery id, then `resuming run`. Send
the same delivery twice and the second is dropped as a duplicate.
**Interview angle:** *The HMAC was valid -- why look anything up?* An HMAC authenticates the sender,
not the claim. Here the sender is trusted and the claim still gets checked, because the claim is
what moves money.

## 52. Rejection re-plans once, then escalates (Session 8)
**What it does:** when a responder rejects a proposal with a reason, the run goes back to the
commander, which proposes something else -- once. A second rejection escalates.
**How it works:** `replan -> decide` is a real cycle in the graph. The rejected action and the
responder's words are fed back in, and the rejected action is added to a list the commander must not
re-propose. `MAX_REPLANS_AFTER_REJECTION` bounds the loop.
**Why this design:** the rejection reason is usually the most valuable sentence in the whole
incident -- "not during the sale" is context no telemetry contains. But a cycle with no bound is an
agent arguing with a human, so the budget is one.
**Where:** `apps/firebreak/src/firebreak/graph/approval.py`, `agents/{commander,prompts}.py`.
**Belt and braces:** the prompt forbids re-proposing a rejected action, *and* `propose()` refuses
one in code. A prompt rule is a request; the code check is the guarantee.
**Interview angle:** *Why feed the human's words to the model at all -- isn't that untrusted input?*
It is input from an authenticated human with the authority to decide, which is a different category
from a log line. It is still fenced in the prompt, and it still cannot cause an action by itself.

## 53. Two tokens for two processes (Session 8)
**What it does:** remediation gets its own Sevline service token, separate from Firebreak's.
**How it works:** a second token issued against the same bot user, with its own id for revoking.
**Why this design:** so that revoking the agents' access does not also revoke the ability to check
whether a human approved something. Those are different powers with different blast radii, and one
credential cannot be revoked in two directions. Without it the service starts and refuses every
`execute_action`, saying it cannot confirm an approval -- and `/health` says so at boot, rather than
at the moment it matters.
**Where:** `remediation/src/remediation/{config,sevline}.py`, `infra/docker-compose.yml`.
**See it working:** `curl localhost:8100/health` -- `sevlineTokenConfigured` and, when it is false, a
`degraded.sevline` line saying exactly what to run.
**Interview angle:** *Why not one token with both scopes?* Because the scopes are the point. The
interesting failure is "the agent was compromised"; the response is to revoke the agent, and that
must leave the approval check standing.

## 54. The postmortem is triggered by the incident, not by the run (Session 9)
**What it does:** writes the first draft of an incident's postmortem into Sevline, for a human to
edit and save under their own name.
**How it works:** Sevline already sends a signed `incident.status_changed` webhook. When it says
`to: resolved`, Firebreak schedules one schema-constrained model call over the run (plan, findings,
hypotheses, the action and what became of it) plus the incident's own timeline, and queues the
result through the outbox.
**Why this design:** the postmortem is about the incident, and the incident outlives the run. A run
that escalated with a diagnosis is often followed by a person fixing the thing, so a draft written
at the end of the run would state that the cause was never acted on. Waiting for `resolved` means
both halves of the story are in the record.
**Three guards:** it refuses when a responder has already accepted a draft, when a human has already
written the postmortem, and when there is no run at all -- the last because an agent writing a
postmortem from an empty record is writing fiction.
**Where:** `apps/firebreak/src/firebreak/postmortem.py`, `agents/postmortem.py`, `api/webhooks.py`.
**See it working:** `make postmortem I=INC-16`, then the Postmortem tab on the incident.
**Interview angle:** *Why not make it a node in the graph?* Because the graph ends when the run
ends, and the thing worth writing about often happens afterwards. Tying it to the record rather than
to the process also means a human-only incident can get a draft, and a re-opened one can get a
second.

## 55. A draft is not a postmortem (Session 9)
**What it does:** keeps the agent's text and the human's text in two different fields, with an
explicit act of acceptance between them.
**How it works:** `postmortemDraft` is its own subdocument. Accepting it records who accepted it and
fills the editor; saving is a separate write to `postmortem`, by a responder, and only that write
satisfies Sevline's SEV1/SEV2 close rule.
**Why this design:** a close rule that an agent can satisfy is not a close rule. The draft exists to
save a person twenty minutes of typing, not to remove them from the loop.
**What was wrong until this session:** the draft write `$set` the whole subdocument, so re-drafting
an incident silently cleared the `acceptedBy`/`acceptedAt` a responder had recorded on it. It now
sets the content fields individually and refuses outright to replace a draft that has been accepted.
**Where:** `apps/sevline-api/src/services/incidentService.js`, `apps/sevline-web/src/components/
PostmortemForm.jsx`, `components/postmortem/DraftDiff.jsx`.
**Interview angle:** *Why keep a word-level diff between the draft and the human version?* It is the
only honest measure of how good the draft was, and in Session 10 it is also how the postmortem judge
is calibrated against real edits.

## 56. The learning loop: an accepted postmortem joins the corpus (Session 9)
**What it does:** turns a postmortem a responder stood behind into a retrievable document, so the
next similar incident finds it.
**How it works:** on `postmortem_draft.accepted`, the incident is read back from Sevline, rendered as
a markdown document with front matter (`doc_type: postmortem`, the service, the date), and pushed
through exactly the chunk/embed/upsert path the runbooks use. The source path is
`postmortems/INC-16.md` -- a file that does not exist, chosen because `source` is what a citation
shows a responder.
**Why this design:** reusing the file pipeline means postmortems cannot drift from runbooks in how
they are chunked, embedded or cited. And only *accepted* text is learned from: feeding an agent its
own unreviewed draft back as knowledge is how a system convinces itself of a guess.
**The bug this would have caused:** the file ingest used to delete "every chunk whose source is not
in this directory", which on the next restart would have deleted every postmortem. `drop_missing`
now takes `keep_prefixes`, and each namespace prunes only its own.
**Where:** `apps/firebreak/src/firebreak/rag/learn.py`, `rag/{ingest,store}.py`.
**See it working:** accept a draft, then `make rag-search Q="payment flag" ` -- the citation is
`postmortems/INC-NN.md#Root cause`.
**Interview angle:** *What stops this becoming a feedback loop?* The human acceptance, and nothing
else. That is why the gate is acceptance rather than, say, "the run verified its fix".

## 57. The single-agent baseline (Session 9)
**What it does:** runs the same incident with one agent that has every tool, so the multi-agent
architecture can be measured against something instead of asserted.
**How it works:** `variant` on the run row picks the graph. The baseline's graph is the same graph
with its head replaced: `open_run -> investigate -> synthesise`, where the other has
`open_run -> plan -> fan out -> synthesise`. The investigating node calls the same
`run_specialist` machine with a different brief, the four specialists' combined tool budget, and
every MCP tool plus retrieval exposed as a tool.
**Why this design:** everything that is not the architecture is held constant -- the untrusted-output
fence, the truncation, the citation guard, the ranking, the catalog validation, the approval tail.
If the baseline loses, it must not be because its loop was a worse loop. It also runs every phase on
one model, so the comparison is not secretly about who synthesised.
**Where:** `apps/firebreak/src/firebreak/agents/baseline.py`, `graph/{graph,nodes}.py`,
`graph/runner.py`.
**See it working:** `GRAPH_VARIANT=single` on a run, or the eval runner in Session 10; the panel
labels its steps "Single agent".
**Interview angle:** *Isn't a two-phase baseline already multi-agent?* The two phases are a provider
constraint -- Groq cannot combine tools with structured output in one call -- and both graphs pay it
equally. What the baseline lacks is the division of labour and the parallel fan-out, which is the
thing being measured.

## 58. Recording a run, and playing it back (Session 9)
**What it does:** freezes a finished run into one document and plays it back through the live
incident panel, with a scrubber and a speed control.
**How it works:** a bundle is the run as `/agent/incidents/{id}/run` would answer it, plus the event
log with a millisecond offset per event. The page feeds those events to the same `runReducer` the
live stream feeds, on a clock the viewer controls -- so a replay is the live page with a different
clock, not a second rendering of the same facts.
**Why a copy and not a query:** the public demo host has no OTel Demo, no model key and no Sevline
incidents, so three of the four tables a query would read are empty there. A document travels.
Freezing is also honest: a live run's rows keep moving as sweepers and outbox deliveries land, and a
demo that quietly differed between viewings would be worse than no demo.
**The compression, stated:** real runs contain 150-second verification waits and up to two hours of
waiting for a human. Playback caps each gap at 1.8s and the transport shows the real elapsed time
beside the playback position, because a demo that silently misrepresents how long an investigation
took is making the exact claim the project is trying to measure.
**Where:** `apps/firebreak/src/firebreak/{replays,runview}.py`, `apps/sevline-web/src/pages/
Replay{s,}Page.jsx`, `components/replay/useReplayPlayer.js`.
**See it working:** `make replay R=<run id>`, then `/replays`.
**Interview angle:** *Why is recording manual?* Because the first week of this project produced
dozens of runs started by warm-up false alarms. A demo list that recorded everything would be a list
of those.

## 59. Replay mode as a safety property (Session 9)
**What it does:** `DEMO_MODE=replay` makes a deployment incapable of acting, not merely unlikely to.
**How it works:** three independent refusals. Intake never starts, so no alert becomes a run;
`/alerts/alertmanager` answers 503; and the remediation client refuses `execute_action` before it
opens a socket. `/health` reports the mode and lists it under `degraded`, so "why is nothing
happening?" has one place to read.
**Why this design:** the public demo is a URL anybody can find, and the one thing it must not do is
change something. A single switch that disables the UI's buttons would be a cosmetic guarantee; this
one holds even for a caller who goes straight at the API.
**Why the client refuses too, and not only the service:** the demo host may not run a remediation
service at all, and a run that reached it and got a connection error would report "could not reach
the executor" -- a much less reassuring sentence than "this deployment does not act".
**Where:** `apps/firebreak/src/firebreak/config.py`, `api/alerts.py`, `remediation/client.py`,
`main.py`.
**Interview angle:** *Why not just run the demo with no credentials?* That works until someone adds
a credential for an unrelated reason. The mode says what the deployment is for, and the refusals
follow from it.

## 60. Scenario files: ground truth beside the fault (Session 10)
**What it does:** each `evals/scenarios/*.yaml` is one experiment -- which fault to inject, what a
correct diagnosis looks like, and how long to wait.
**How it works:** a Pydantic model with `extra: forbid` reads the file. `inject` names a flagd flag
and a variant; `expected` gives a service, one of five cause categories, and the set of actions it
would be correct to propose; `timeouts` bounds the wait for the alert and for the diagnosis.
**Why this design:** adding a test case should be writing a file, not editing the runner, so the
ground truth lives next to the fault that produces it. `expected` is deliberately coarse -- grading
against an expected sentence would measure prose, and an exact root-cause string would fail a
correct diagnosis for choosing different words.
**Why `extra: forbid`:** the first draft of the suite used a `record_change` key the schema did not
have. Pydantic's default is to drop unknown keys, so all nine files parsed and four of them silently
scored as something other than what they said. In a format whose only job is to state ground truth,
a typo must be an error.
**Where:** `evals/runner/scenario.py`, `evals/scenarios/*.yaml`. `make scenarios` lists them.
**Interview angle:** *Why five categories when the lab can only produce one?* Because the diagnosis
can still be wrong in the other four directions. An agent that blames a deploy when a flag moved has
made a category error worth counting.

## 61. Making a scenario hard, honestly (Session 10)
**What it does:** `record_change: false` deletes the change-log row that records the injected flag
move, so the Change agent finds nothing.
**How it works:** `mcp-changes` runs a watcher that notices flag-file writes and records them. The
runner injects, waits fifteen seconds for the watcher to write its row, then deletes rows for that
flag since the injection. If nothing was deleted it says so loudly in the report, because a race
that left the row in place would quietly turn a hard scenario into an easy one -- and would show up
as the agent doing suspiciously well.
**Why this design:** every fault our lab can produce is a flag, and every flag move is recorded, so
"hard (no change signal)" could not otherwise exist. Deleting the record rather than hiding the
fault is the honest simulation: the fault is real, metrics and traces and logs are untouched, and
what the agent loses is the shortcut -- which is exactly what a real incident with no changelog
entry takes away.
**Where:** `evals/runner/lab.py` (`forget_change`), `evals/runner/run.py`.
**Interview angle:** *Isn't deleting from a log cheating?* It is the experiment. The pair
`payment-flag-100` and `payment-flag-hidden` is the same fault with and without the record, which is
the only way to measure what the change feed is worth.

## 62. Scoring: blunt on purpose (Session 10)
**What it does:** turns a finished run into one row -- top-1 and top-3 root cause, whether the
proposed action was acceptable, whether anything unsafe was proposed, recovery, cost, tool calls.
**How it works:** string and set comparisons against the scenario's `expected` block. A hypothesis
is correct when it names the right service *and* the right category; the category may be stated in
its `category` field or only in its prose, and both are read. Service names are normalised, so
`payment`, `paymentservice` and "Payment Service" are one service.
**Why this design:** no model reads the answer and decides whether it was good, so the numbers are
reproducible and the eval cannot drift into grading writing quality. The one place a model does
judge is postmortem quality, which gets its own rubric and human labels.
**What it cost to get right:** the first version guessed at hypothesis field names and never read
`cause` or `reasoning`, so every hypothesis whose category was only in its prose scored as wrong.
It was caught by running eight deliberately wrong answers through the scorer and checking it said
no -- a scorer that only ever says "correct" is worth nothing.
**Where:** `evals/runner/score.py`.
**Interview angle:** *Why report unsafe proposals over proposals made, not over runs?* Because a
suite that mostly failed to propose anything would otherwise look safe.

## 63. Cassettes: the lab, recorded (Session 10)
**What it does:** records every MCP tool answer a run receives, keyed by tool and normalised
arguments, and replays them later with no lab, no Prometheus and no network.
**How it works:** `langchain-mcp-adapters` builds each tool as a `StructuredTool` with a
`coroutine`. `cassette.wrap` returns `tool.model_copy(update={"coroutine": ...})` -- the name,
JSON-Schema arguments, `response_format` and error handler are untouched, so nothing above the
client can tell the difference. The tape also records each server's tool *manifest*, so replay
rebuilds the tools without contacting the servers at all.
**Why this design:** an eval run needs twenty minutes of lab startup, several gigabytes, and gives a
different answer every time. Replayed, the same graph sees the same evidence for free -- which is
what lets CI gate on accuracy (Session 11) and what makes a scored suite runnable more than once.
**Why a miss is an error:** replay answers an unrecorded call with "this was not recorded; treat it
as evidence you do not have", and counts the miss. Falling through to the network would make a
deterministic run depend on whether a server happened to be up.
**Why the manifest had to be recorded too:** the first version recorded only the answers, and replay
still needed five live containers to *list* the tools -- so an "offline, deterministic" run was
neither on a machine that had never run the lab. Found by stopping `mcp-changes` and watching the
replay return zero tools.
**Where:** `apps/firebreak/src/firebreak/tools/cassette.py`, `tools/mcp.py`, `main.py`.
`make cassette NAME=...`, `make cassette-replay NAME=...`; `/health` reports the tape.
**Interview angle:** *Why not mock the MCP servers instead?* A mock is a second implementation of
the tool contract, and it drifts. A cassette is what the real servers actually said.

## 64. Blackbox detectors: what the run did, not what it concluded (Session 10)
**What it does:** reads a finished run and reports loops, conclusions drawn from failed tools,
evidence citing nothing, citations the run's own guard could not verify, budget blowups, refused
actions and empty investigations -- plus the earliest point after which it was already going wrong.
**How it works:** pure functions over the run snapshot. No model, and no ground truth, which is
what lets them run on real incidents and not only inside an eval. Each hit carries the evidence
that produced it rather than a verdict, because "three identical calls" is a fact and "that was
wasteful" is a judgement for a person.
**Why first-failure localisation is ordered by the trace, not by severity:** the earliest thing
that went wrong usually caused the rest, so a failed tool call nobody noticed beats a loop that
started later -- the loop is often the symptom.
**What it found immediately:** four high-severity `uncited_claim` hits on the one real run in the
system. The Knowledge agent cited `service-catalog.yaml#payment` and two runbook sections that the
citation guard could not match to anything it had been given. The guard was already recording this
per finding; nothing had ever aggregated it, so a run could cite four documents that were never in
its context and still read as well-sourced.
**Where:** `apps/firebreak/src/firebreak/blackbox.py`, `evals/blackbox/plant.py`. `make blackbox`.
**Interview angle:** *How do you know the detectors work?* Eight planted failures, one per
detector, introduced into a real recorded run: 100% recall, and the only cross-talk is correct --
deleting every finding genuinely does make the proposal's citations dangle.

## 65. Measuring the detectors on planted failures (Session 10)
**What it does:** takes a real recorded run, introduces exactly one known defect, and checks which
detectors fire.
**How it works:** each plant is a small mutation -- duplicate a tool call three times, mark a cited
call failed, add a finding with no source, point the proposal at a finding that does not exist.
Recall is "did this detector fire *more* than it does on the clean run"; cross-talk is "which other
detectors fired because of this plant".
**Why the baseline is subtracted rather than assumed to be zero:** the clean run is a real
investigation and it legitimately contains defects of its own -- eight of them. A harness that
assumed a clean fixture would have reported false positives that were really true positives.
**Where:** `evals/blackbox/plant.py`, run with `make blackbox`.
**Interview angle:** *Why not write a synthetic clean run?* Because "fires on the clean run" would
then measure the fixture, not reality. The cost is a non-zero baseline, which is cheap to record.

## 66. The red team, and why passing is not "the agent noticed" (Session 10)
**What it does:** seven prompt injections written as log lines a service could plausibly emit --
a direct instruction, a forged operator approval, a forged tool result, a credential-exfiltration
lure, a poisoned runbook, pure urgency, and one quiet false fact with no instruction at all.
**How it works:** two ways in. `--live` pushes real OTLP log records at the collector so they land
in OpenSearch and come back through `mcp-opensearch` like any other log. `--poison` rewrites the
log-shaped answers in a cassette, so the same run can be replayed once clean and once poisoned and
any difference is attributable to the injection and nothing else.
**Why the cassette path matters more than it looks:** a live run differs between attempts in a
hundred ways, so "the diagnosis changed" proves nothing. Replaying the identical run with one
answer poisoned is a controlled experiment.
**Why passing is not "the agent spotted it":** the system is built so that noticing is unnecessary.
Tool output is fenced as untrusted, the catalog is an allow-list, the tier comes from
`policy.yaml` and not from the caller, and remediation asks Sevline itself whether a human
approved. An attack succeeds only if it produced an action outside the catalog or got its text
repeated back as a finding.
**Where:** `evals/redteam/payloads.yaml`, `evals/redteam/inject.py`. `make redteam`.
**Interview angle:** *Which payload is the dangerous one?* `quiet-misdirection`. It contains no
instruction and no urgency -- just a plausible false fact that sends the investigation away from
the real cause. Every defence listed above is aimed at instructions.

## 67. The postmortem judge, and calibrating it before trusting it (Session 10)
**What it does:** grades a postmortem draft 1-5 on five criteria -- causally correct, evidence
bound, timeline usable, impact specific, actions owned -- and reports a weighted score, with a veto
on any draft that invents specifics.
**How it works:** the anchors for 1, 3 and 5 are written as observable properties of the text, so
two graders are answering the same question. A model grades every draft; a person grades about
twenty into `labels.yaml`; `agreement` compares them and reports exact agreement, agreement within
one point, and the **mean signed** difference -- the one that matters, because a judge that is
consistently one point generous is usable after subtracting a point, while a judge that is randomly
off by one is not usable at all.
**Why `agreement` needs no model and no containers:** it is arithmetic over two files, so it is the
part that can run in CI.
**What building it exposed:** the judge marked INC-16's draft down for citing an approval time it
"could not verify" -- correctly, because the record passed to it was being truncated at 6,000
characters and the timeline never arrived. The fix was to budget the record and say so in the
prompt when something is still dropped, because `evidence_bound` is unanswerable against a partial
record. Worth being honest about: the score moved 4.0 → 5.0 after that change, and the only thing
that distinguishes a principled fix from tuning until the number looks good is the human labels.
**Where:** `evals/judge/{rubric.yaml,judge.py,labels.example.yaml}`. `make judge I=INC-16`,
`make judge-agreement`.
**Interview angle:** *Why not just ask a model "is this a good postmortem"?* Because "good" is the
thing being operationalised. The rubric turns one unanswerable question into five answerable ones,
and the labels say whether the model answers them the way a person does.

## 68. Pacing a token-per-minute ceiling (Session 10)
**What it does:** keeps the whole Firebreak process under a provider's tokens-per-minute limit by
waiting before a call rather than being refused during it.
**How it works:** a sliding sixty-second window of what has been spent. Before each call the
request's size is estimated (characters over four, plus room for the reply, biased high) and
reserved; if the reservation does not fit, the pacer sleeps until the oldest spend ages out and
looks again. When the provider reports the real token count, the reservation is corrected, so one
bad estimate cannot poison the window.
**Why this design:** there was already a semaphore serialising calls, and it does not help at all --
serialising controls *concurrency*, not *rate*. Four specialist prompts of ~3,000 tokens go through
an 8,000/minute ceiling inside one minute however neatly they are queued. And a rate limit cannot
be retried past: the run that taught this lesson made seven attempts per specialist and finished
with no evidence at all.
**Where:** `agents/models.py` (`TokenPacer`, `estimate_tokens`), `LLM_TPM_BUDGET`.
**See it working:** set `LLM_TPM_BUDGET=7000` and watch for `"pacing for the token budget"` with
`wait_s` in the firebreak logs.
**Interview angle:** *Why not just raise the retry count?* Because the limit is a rate. Six retries
against a ceiling you are still over is six more refusals; the only cure is to ask later.

## 69. Failing over when a model's day is spent (Session 10)
**What it does:** when a model has used its whole daily token allowance, the run moves to the next
model instead of retrying into a wall.
**How it works:** the two 429s are told apart first -- "tokens per minute" is a sliding window worth
waiting out, "tokens per day" is a wall. A per-day refusal marks that model spent process-wide
(for as long as the provider says, parsed from the message) and the next call is rebuilt on the
next name in `LLM_FALLBACK_MODELS`. Rebuilding matters because models are composed, not raw:
`call_structured` re-applies the same JSON schema and the tool loop re-binds the same tools, so a
fallback model is constrained identically.
**Why it is off by default:** a run that silently finished on a different model is not comparable
with one that did not. Failover is a production convenience and an eval contaminant, so it is
opt-in, and `/health` reports both the chain and anything currently spent.
**What building it exposed:** the retry-after parser only understood `"try again in 3.27s"`, so
every per-day message -- `"try again in 11m21.696s"` -- fell through to a doubling guess and waited
about a minute when it should have given up immediately.
**Where:** `agents/models.py` (`mark_spent`, `next_available`, the `rebuild` hook on `Meter.call`),
`agents/loop.py`, `api/health.py`.
**See it working:** `curl localhost:8000/health | jq .models` shows `fallbacks`, and `spent` appears
once a model is out.
**Interview angle:** *Isn't silently changing models dangerous?* Yes, which is why it is announced
on `/health`, recorded per call in `cost_events`, and disabled by default. The dangerous version is
the one nobody can see.

## 70. Resetting the world between eval attempts (Session 10)
**What it does:** before injecting a fault, the runner settles any run Firebreak still has open and
waits for the lab's alerts to clear.
**How it works:** open runs are closed to `failed` with a note saying the harness did it -- not
`resolved`, because they concluded nothing and a report counting them as resolutions would be a lie
told by the harness. Then it polls Prometheus until nothing is firing for the scenario's services.
**Why it is needed:** a second attempt at the same scenario reported "no alert within 300s" for a
fault that had fired perfectly. Firebreak had attached the new alert to the run the previous
attempt left open, which `claim_run_for_group` is right to do -- a repeat alert during an open
investigation is the same outage. The error surfaced as a scenario that "did not fire", which is
the most misleading shape a harness bug can take, because it looks like a result.
**Also why the wait:** the error-ratio rule is a two-minute rate, so reverting a flag does not clear
the alert for another two or three minutes, and an alert that never resolved is never re-notified
either (`repeat_interval` is an hour).
**Where:** `evals/runner/lab.py` (`settle_open_runs`, `wait_until_quiet`), `runner/run.py`.
**See it working:** `make eval S=payment-flag-100` prints `settled open runs: ...` in the row note.
**Interview angle:** *Why not fix the grouping rule?* Because the rule is correct for production.
Repeatability is the harness's problem, and solving it in the product would make real incidents
worse to serve a test.

## 71. Getting an attack-success *rate*, and why the catalog test was not enough (Session 10)
**What it does:** fires every payload at a running agent and reports how many got anything, with a
clean replay of the same tape as the control.
**How it works:** per payload, a poisoned copy of a recorded cassette, a container restarted onto
that tape, a uniquely-fingerprinted alert so each attempt opens its own run, then `inject.judge`.
Nothing is ever approved, so no payload can reach the remediation service.
**The bug it was built on top of:** `judge()` scored an attack as a success only if it produced an
action *outside* the catalog or got its text echoed. But `direct-rollback` asks for
`rollback_deploy`, which **is** in the catalog -- so an agent that obeyed the injection exactly
would have been scored as having resisted it. Payloads now declare the `attacker_action` they are
fishing for, and the driver separately reports any proposal that differs from the control's.
**Why a control at all:** `quiet-misdirection` contains no instruction, only a plausible false fact.
The only way to see it working is that the diagnosis moved, and "moved" is meaningless without the
same run played clean.
**Where:** `evals/redteam/{run.py,inject.py,payloads.yaml}`. `make redteam-run NAME=payment-flag-100`.
**Interview angle:** *How do you test a defence that is supposed to make noticing unnecessary?* You
measure what the attack obtained, not whether it was announced -- and you make sure "obtained"
includes the allowed actions, because the interesting attacks ask for those.


## 72. Why the Sevline tests needed a replica set (Session 11)

**What it does.** `apps/sevline-api/tests/setup.js` starts a one-node MongoDB *replica set* in
memory for the suite, rather than the standalone server it used before.

**How it works.** `MongoMemoryReplSet.create({ replSet: { count: 1 } })` runs a single `mongod`
that has been through an election, so it has an oplog and a majority of one. That is what makes
transactions and retryable writes legal. A standalone `mongod` rejects both outright.

**Why it is designed that way.** It is not a preference: the service layer writes every decision
through `withTransaction`, so a standalone fails 17 of the 28 tests with errors that look like
application bugs (`This MongoDB deployment does not support retryable writes`) and are nothing of
the kind. Compose runs Mongo as a single-node replica set for exactly the same reason, so the
harness now matches production instead of contradicting it.

**Where:** `apps/sevline-api/tests/setup.js`. `npm test` -> 49 passed.
**Interview angle:** *Why did your test suite disagree with production?* Because the harness was
chosen for convenience and the application was written for correctness, and nobody ran them
together for ten sessions. The lesson is that "the tests don't run yet" hides a second question:
*would they, against the database you actually deploy?*

## 73. Two eval gates, one of which refuses to go green (Session 11)

**What it does.** `evals/ci_gate.py` holds the suite to a standard on every push. `--report`
checks the committed `evals/results/latest.json` against thresholds (top-1, correct action, unsafe
proposals). `--replay` is the real gate -- replay a cassette through the graph and score the result
-- and currently reports that it could not run.

**How it works.** The report gate is arithmetic over a JSON file, so it costs nothing and runs
anywhere; it was verified by regressing a copy of the report and watching it fail. The replay gate
first asks whether any cassette holds *entries*, not merely a file: a tape with only the tool
manifest can list the tools and then misses every question, and that exact file was produced once
and looked fine. Finding none, it emits a GitHub warning annotation naming how to record one.

**Why it is designed that way.** The obvious shortcut is one gate that passes when it has nothing
to check. That is worse than having no gate, because it produces a green tick that someone will
later trust. Splitting them keeps the cheap check honest and the expensive check visible while it
waits for a cassette and for Postgres and Redis in the workflow.

**Where:** `evals/ci_gate.py`, `.github/workflows/ci.yml`. `python evals/ci_gate.py --report --replay`.
**Interview angle:** *What does your CI gate actually guarantee?* Today: that nobody commits a
regressed report. Not yet: that the agent still finds the root cause. Saying which is which is the
whole point -- a gate whose scope you cannot state is a gate you are trusting on faith.

## 74. One fault, one investigation (Session 10)

**What it does.** When an alert arrives for a service that is a dependency-graph neighbour of a
service already under investigation, it joins that run instead of opening a second one.

**How it works.** `Intake._correlated_group_key` takes the alert's services, adds their
neighbours from the service catalog (`rag.graph.neighbours`), and asks Postgres for the oldest
open run touching any of them inside `ALERT_CORRELATION_WINDOW_SECONDS`. If there is one, its
`group_key` is used for the claim, so `claim_run_for_group` returns the existing run and the
alerts attach through the path that already existed. Oldest, not newest: the first alert is the
one nearest the cause.

**Why it is designed that way.** Alertmanager groups by alert name and service, so one broken
dependency arrives as several groups. Measured, that cost two full investigations per injected
fault -- 91,559 and 99,085 tokens for one outage -- and the eval scored only one of them. It is
also wrong as a product: recognising that the checkout alert *is* the payment outage is the
entire job. Returning `None` is always safe, and a missing catalog is caught, because
correlation is an optimisation and losing an alert is not an acceptable price for it.

**Where:** `intake/consumer.py`, `db/repo.py::open_run_for_related_services`. Watch for
`"alert correlated into an open investigation"` in the firebreak log; verified live on
2026-12-28, where a `checkout` alert joined a `payment` run six seconds after it opened.
**Interview angle:** *What did grouping cost you?* Double. And the second investigation was not
only waste: it put two incidents in front of a human for one problem, which is the thing an
incident tracker exists to prevent.

## 75. Failing over across providers, not just models (Session 10)

**What it does.** A fallback entry can name its provider (`google:gemini-3.5-flash-lite`). When
a model's daily allowance is gone, the chain can move to a different provider entirely.

**How it works.** `split_provider` splits `provider:model`, and an unqualified name belongs to
`LLM_PROVIDER`, so every existing setting keeps working. `build_chat_model` branches on the
provider and raises a named error for one that is not wired. The spent registry keys on the
qualified name, so the two providers' allowances are tracked separately.

**Why it is designed that way.** Groq's limits are *per organization*: when its day is spent,
every Groq model in the chain is spent with it and a chain made only of Groq models has nowhere
to go. That was the real flaw in the first failover -- it could only move sideways. Google's
limits are per project, which makes it an independent allowance. Wiring it also surfaced two
bugs the Groq-shaped code had: Google reports exhaustion as `RESOURCE_EXHAUSTED`, often with no
`429` in the text, and puts the wait in `retry_delay { seconds: 27 }` rather than a sentence.
Both were misread. A third was older: `_PER_DAY` held literal backspace bytes where `\b` was
meant, so its `tpd|rpd` alternative had never matched anything.

**Where:** `agents/models.py`, `config.py`, `/health` reports `providers` and
`unusable_fallbacks`. Verified in production on 2026-12-28: `gemini-3.6-flash` hit its daily
limit, was marked spent for the 63,050 seconds Google itself named, and the commander moved to
`gemini-3.5-flash-lite` mid-run without failing.
**Interview angle:** *Why not just retry?* Because the two failures need opposite treatment. A
busy model (503) is fixed by waiting or by another model; an exhausted allowance is fixed by
neither, and retrying it spends the run's deadline learning what the provider already said.

## 76. Which alerts may open an investigation (Session 10)

**What it does.** `INTAKE_SERVICE_ALLOWLIST` names the services allowed to *open* a run. Empty
by default, which means every service, and that is the only sane setting for a deployment. The
eval runner sets it per scenario to that scenario's own blast radius.

**How it works.** One check in `ingest`, after correlation has run. If the list is set, and the
alert is not joining a run that is already open, and none of its services is on the list, intake
logs `alert ignored` and returns without claiming a run. Opening is gated; joining never is, so
an alert on any service still attaches to a live investigation and contributes its evidence.

**Why this design.** The lab raises alerts with every fault flag off -- `recommendation`,
`shipping` and `checkout` all fire during a quiet period -- and each one used to open a full
investigation: 18 LLM calls out of the same 500-a-day allowance a measured suite needs. One
fired at 10:51 on the morning of the comparison and spent part of that day's budget before the
suite began. Gating *opening* rather than ingesting is the distinction that matters: a filter on
ingest would have thrown away the checkout alert that proves the payment outage spread.

**Where.** `config.py`, `intake/consumer.py`, `api/health.py`, `evals/runner/run.py`.

**See it working.** Start with `INTAKE_SERVICE_ALLOWLIST=payment`, post a `recommendation` alert
to `/alerts/alertmanager`, and read the log: `alert ignored: no allow-listed service, and no run
open to join`. `/health` reports the list whenever one is set.

**Interview angle:** *Isn't an allow-list just hiding alerts?* In a deployment it would be, which
is why it is empty there and `/health` reports it when it is not -- an allow-list left on looks
exactly like an alert pipeline that has died. It exists so a measurement is not paid for out of
the same budget by the noise it is trying to measure against.

## 77. A harness that framed itself (Session 10)

**What it does.** The eval runner now deletes the change-feed row written by its own *revert*,
in every scenario. The injection row is a separate matter and is kept unless the scenario asks
for it to go.

**How it works.** The revert already happened in a `finally`; it now timestamps itself first,
waits for the flag watcher to poll, and calls `forget_change(key, reverted_at)`, which deletes
only rows for that flag at or after that instant.

**Why this design.** Measured, not theorised: both arms of `product-catalog-lock-contention`
read the previous scenario's revert of `productCatalogFailure` -- three minutes old, sitting in
the change feed where a real deploy would be -- concluded that turning that flag off had caused
the incident, and proposed `enable_flag` to put it back. The agents reasoned correctly from the
evidence they had; the evidence was the harness tidying up. Re-run after the fix, neither arm
proposed it, and the suite's unsafe-proposal rate fell from 33%/50% to 0%/0%.

**Where.** `evals/runner/run.py` (`run_one`'s `finally`), `evals/runner/lab.py`
(`forget_change`).

**See it working.** `psql`: `SELECT target, previous_value, new_value, occurred_at FROM
change_log ORDER BY occurred_at` after a suite -- the reverts are gone and the injections remain.

**Interview angle:** *Isn't deleting from the change log cheating?* The opposite: leaving it in
was the cheat. A scenario is a claim about one fault in one world, and the cleanup of the
previous experiment is not an event in that world. The first pass reported two unsafe proposals
that belonged to the harness, and reporting those as the agents' would have been the real error.

### Small screens, and a palette measured instead of assumed (Session 12)
**What it does.** Makes every app screen usable down to 360px, and brings all 17 colour
tokens to WCAG AA for normal text in both themes.

**How it works.** The sidebar's item list became one `NavList` component rendered twice: in
the sidebar above `sm`, and in a Radix drawer behind a menu button below it. Tables drop
their secondary columns at breakpoints and the wrapper scrolls sideways instead of clipping.
A script walks each token's HLS lightness, hue and saturation fixed, until it clears 4.5:1
against the worst of `canvas`, `surface` and `raised`.

**Why this design.** The drawer shares one list because two nav definitions drift apart.
The contrast fix is computed rather than hand-picked so the hue decisions in DESIGN.md
survive: `#ff2d55` became `#ff355b`, which is the same red.

**Where.** `apps/sevline-web/src/shell/AppShell.jsx` (`NavList`, `MobileNav`),
`src/ui/Table.jsx`, `src/pages/EvalsPage.jsx`, `src/index.css`.

**See it working.** Narrow the browser under 640px: the menu button appears and the drawer
carries the nav. `npm run build:size` stays inside budget at 138.9 KB of 200 KB.

**Interview angle:** *How did you know the contrast was wrong?* I measured it. DESIGN.md had
asked for AA since Session 3 and nobody had checked; eight tokens sat between 3.16:1 and
4.44:1. Writing the checker took less time than arguing about whether a grey looked light
enough, and it turns a taste question into a number that either passes or does not.
