# Sevline

Incident tracking for small engineering teams. Each outage gets one record,
from the first report to the postmortem, with a history that can't be
rewritten afterwards.

![Incident detail](docs/screenshots/incident-detail.png)

## The problem

When production breaks at a small company, the response happens in a Slack
thread. Someone notices, a few people jump in, the fix goes out, and the
thread scrolls away. A week later nobody can say when it started, who was in
charge, how long it took or why it happened, and the postmortem that was
supposed to prevent the next one never got written.

Sevline is the smallest tool I could build that fixes this. It gives the
incident an owner, moves it through a workflow that can't be skipped,
timestamps every step automatically, and won't let a serious incident be closed
until someone has written down the root cause.

## What it does

**Reporting.** Anyone on the team can report an incident with a severity from
SEV1 (core service down) to SEV4 (cosmetic), the affected services and a
description. Incidents get readable keys like `INC-12`.

**Running the incident.** A responder takes command, then moves the incident
through `Investigating → Identified → Monitoring → Resolved → Closed`. Each
button shows why it's disabled when a move isn't allowed yet, for example
"Someone must take command before the incident can progress".

**Timeline.** Every status change, severity change, hand-over of command and
note is recorded with who did it and when. Events can be added but never
edited or deleted.

**Time-in-status strip.** The top of each incident shows a bar split by how long
it spent in each status, so you can see at a glance whether the time went into
finding the cause or into confirming the fix.

**Postmortems.** Once resolved, responders write a summary, root cause, impact
and action items with owners. SEV1 and SEV2 incidents can't be closed without
at least a summary and a root cause.

**Dashboard.** The incident list shows open incidents per severity, postmortems
still owed, and average time to acknowledge and to resolve over the last 30
days. Filters and search (by title or `INC-12`) live in the URL, so a filtered
view can be shared.

**Two people, one incident.** If someone else changed the incident while you
were looking at it, your action is rejected with "Someone else updated this
incident while you were working. Nothing was saved." and a button to load the
latest version, instead of silently overwriting their change.

|                                                  |                                                                       |
| ------------------------------------------------ | --------------------------------------------------------------------- |
| ![Incident list](docs/screenshots/incidents.png) | ![Close blocked until postmortem](docs/screenshots/close-blocked.png) |
| Incident list with the stats bar                 | A SEV1 can't close until its postmortem exists                        |

## Roles

|                                           | Reporter | Responder |
| ----------------------------------------- | -------- | --------- |
| Report incidents, add notes               | Yes      | Yes       |
| Take command, change status, edit details |          | Yes       |
| Write postmortems                         |          | Yes       |

New sign-ups are always reporters. Responder access is granted, never chosen at
registration (the server ignores any `role` sent by the client).

## How an incident moves

```mermaid
stateDiagram-v2
    [*] --> Investigating: reported
    Investigating --> Identified: needs a commander
    Identified --> Investigating: wrong theory
    Identified --> Monitoring: fix applied
    Monitoring --> Investigating: fix didn't hold
    Monitoring --> Resolved
    Resolved --> Investigating: reopened
    Resolved --> Closed: SEV1/SEV2 need a postmortem
    Closed --> [*]
```

Going backwards is allowed where it happens in real incidents. Skipping ahead
isn't. Closed incidents are read-only.

## Architecture

```mermaid
flowchart LR
    subgraph client [client: React 19 + Vite]
        UI[Pages and components] --> RQ[TanStack Query hooks]
    end
    subgraph shared [shared]
        Rules[Status rules<br/>checkTransition]
        Schemas[Zod schemas]
    end
    subgraph server [server: Express 5]
        R[Routes] --> MW[requireAuth / requireRole / validate]
        MW --> C[Controllers] --> S[Services] --> M[Mongoose models]
    end
    RQ -- "/api, session cookie" --> R
    UI -. imports .-> Rules
    UI -. imports .-> Schemas
    MW -. imports .-> Schemas
    S -. imports .-> Rules
    M --> DB[(MongoDB)]
```

The repository is an npm workspace with three packages:

```
shared/   status rules and Zod schemas, imported by both sides
server/   Express API: routes → middleware → controllers → services → models
client/   React app: pages, components, API hooks
```

![Code0 graph of the repository](docs/screenshots/code0-graph.png)

Code0's module graph of this repository: server in green, client in blue, and
`shared/src` in the middle. Both sides depend on `shared/src`, and nothing in
`shared` depends on either side.

### Design decisions

**The rules live in one place.** `shared/src/incident.js` defines which status
changes are allowed and why one might be refused. The server enforces it and
the UI uses the same function to decide which buttons to enable and what reason
to show. They can't drift apart, and the server never trusts the client's
verdict.

**Optimistic concurrency on every write.** Each incident carries a `version`.
Every write sends the version the user saw, and the database update only
matches if that version is still current (`findOneAndUpdate` with the version
in the filter, which is atomic). The version is checked before any business
rule, so a stale request gets an honest 409 instead of a confusing rule error.

**An append-only timeline.** Timeline events are blocked from updates and
deletes in the Mongoose model itself, not just by the absence of a route, so a
future endpoint can't rewrite history by accident.

**Postmortems follow the worst severity.** Each incident tracks a
`peakSeverity` that only ever moves towards more severe. Re-triaging a SEV1 to
SEV4 is allowed, but it doesn't cancel the postmortem the SEV1 required.

**Any responder can act, not only the commander.** An absent commander shouldn't
block the response. Taking over command is one click and is recorded in the
timeline.

**Sessions in an httpOnly cookie.** The JWT is in an `httpOnly`, `SameSite=Lax`
cookie, so page scripts can't read it and other sites can't send it with
cross-site POSTs. The user is reloaded from the database on every request, so a
role change or deleted account takes effect immediately.

**One error shape.** Every error is `{ error: { code, message, details? } }`. The
client branches on `code`, and `message` is always safe to show. 400 means
malformed input, 403 means wrong role, 409 means a conflict, and 422 means the
request was valid but broke a workflow rule.

## Tech stack

|            | Choice                                                | Why                                                                            |
| ---------- | ----------------------------------------------------- | ------------------------------------------------------------------------------ |
| Database   | MongoDB 8 with Mongoose 9                             | Required stack. Incidents with embedded postmortems map naturally to documents |
| API        | Express 5                                             | Async errors reach the error handler without wrappers                          |
| Validation | Zod 4                                                 | One schema validates on the server and gives instant feedback in forms         |
| Frontend   | React 19, Vite, React Router, TanStack Query          | Query handles caching, polling and refetching after writes                     |
| Styling    | Tailwind CSS 4, IBM Plex Sans                         | A small token set; colour is reserved for severity and status                  |
| Auth       | bcrypt, JWT in an httpOnly cookie, express-rate-limit |                                                                                |
| Logging    | pino                                                  | Structured logs, with cookies and auth headers redacted                        |
| Tests      | Vitest, Supertest, mongodb-memory-server              | API tests run against a real in-memory MongoDB                                 |
| CI         | GitHub Actions                                        | Lint, format check, tests and build on every push                              |

## Getting started

You need **Node 22+** and **Docker** (for MongoDB).

```bash
git clone https://github.com/jeett25/sevline.git
cd sevline
npm install
cp server/.env.example server/.env   # then set JWT_SECRET (openssl rand -hex 32)
docker compose up -d mongo
npm run seed                          # resets the local database to demo data
```

Run the API and the client in two terminals:

```bash
npm run dev --workspace server        # http://localhost:4000
npm run dev --workspace client        # http://localhost:5173
```

Open http://localhost:5173 and use a demo account (password `sevline-demo`).
The sign-in page has buttons that fill these in:

![Sign in](docs/screenshots/login.png)

| Email              | Role      |
| ------------------ | --------- |
| priya@sevline.dev  | Responder |
| daniel@sevline.dev | Responder |
| sam@sevline.dev    | Reporter  |

The seed creates six incidents in different states: a closed SEV2 with a full
postmortem, a resolved SEV1 still waiting for its postmortem, and others
under investigation.

### Environment variables (`server/.env`)

| Variable        | Default                 | Purpose                                                                                                |
| --------------- | ----------------------- | ------------------------------------------------------------------------------------------------------ |
| `MONGODB_URI`   | required                | MongoDB connection string                                                                              |
| `JWT_SECRET`    | required                | At least 32 characters; the server refuses to start otherwise                                          |
| `PORT`          | `4000`                  | API port                                                                                               |
| `CLIENT_ORIGIN` | `http://localhost:5173` | Allowed CORS origin                                                                                    |
| `TRUST_PROXY`   | `0`                     | Number of reverse proxies in front of the app (1 on most hosts), so rate limits see the real client IP |
| `NODE_ENV`      | `development`           | `production` also serves the built client from the API                                                 |

### Scripts (from the repository root)

| Command         | Does                                                                   |
| --------------- | ---------------------------------------------------------------------- |
| `npm test`      | Runs the shared and server test suites                                 |
| `npm run lint`  | ESLint across all packages                                             |
| `npm run build` | Builds the client into `client/dist`                                   |
| `npm run seed`  | Resets the local database (refuses to run against non-local databases) |

## Testing

There are 116 automated tests, and CI runs them on every push.

- **Shared rules (88 unit tests).** Every allowed and disallowed status change
  is generated from the rules table, so the tests can't drift from it. They
  also cover the commander rule, the postmortem rule across all severities and
  incomplete postmortems, the peak-severity rule, and closed being terminal.
- **API (28 integration tests)** against an in-memory MongoDB:
  - a full SEV2 lifecycle from report to close, checking the timeline at the end
  - every workflow rule and its error code
  - two requests racing on one incident (exactly one wins, the other gets 409)
  - a stale replay gets 409
  - the postmortem can't be skipped by downgrading severity
  - registration ignores a client-sent role, and login doesn't reveal which
    emails exist
  - tampered tokens are rejected
  - validation errors include field details, and malformed ids and JSON get a
    clean 400 or 404
  - search treats regex characters as plain text
  - stats are correct
  - timeline events can't be modified

I also tested the main workflows by hand in the browser: reporting (including
the validation errors), taking command, each status change, reopening, writing
and saving a postmortem, closing, signing out and being sent back to sign-in,
and the empty states. The two-people-at-once case is covered by the API tests
above rather than by hand.

## API

All routes are under `/api` and need a session cookie except register, login
and health.

| Method | Route                               | Who       | Does                                                  |
| ------ | ----------------------------------- | --------- | ----------------------------------------------------- |
| POST   | `/auth/register`                    | anyone    | Create a reporter account and sign in                 |
| POST   | `/auth/login`                       | anyone    | Sign in                                               |
| POST   | `/auth/logout`                      | anyone    | Clear the session cookie                              |
| GET    | `/auth/me`                          | signed in | Current user                                          |
| GET    | `/incidents?status&severity&q&page` | signed in | List and search (`status=open` for all open statuses) |
| POST   | `/incidents`                        | signed in | Report an incident                                    |
| GET    | `/incidents/:id`                    | signed in | Incident with its timeline                            |
| PATCH  | `/incidents/:id`                    | responder | Edit title, description, severity or services         |
| POST   | `/incidents/:id/commander`          | responder | Take command                                          |
| POST   | `/incidents/:id/transitions`        | responder | Change status `{ to, note?, version }`                |
| POST   | `/incidents/:id/notes`              | signed in | Add a note                                            |
| PUT    | `/incidents/:id/postmortem`         | responder | Save the postmortem                                   |
| GET    | `/stats`                            | signed in | Open counts, postmortems owed, MTTA and MTTR          |
| GET    | `/health`                           | anyone    | Liveness and database status                          |

## How I used Code0

I used Code0 (Frigga's AI engineering workspace for VS Code), with Claude Code
as its engine, for six pieces of real work. For each one I recorded what I
asked, what it did, what I checked myself and what changed. The full write-ups
are in [docs/CODE0_LOG.md](docs/CODE0_LOG.md).

| #   | Activity                                             | Code0 feature              | What came of it                                                                                                                                                                     |
| --- | ---------------------------------------------------- | -------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Trace a status change from the route to the database | Chat with codebase context | All 23 file and line references were correct. One claim was wrong: it cited a README that didn't exist yet                                                                          |
| 2   | Unit tests for the shared workflow rules             | Test Writer agent          | 88 tests generated from the rules table. I removed a duplicate test and one that locked in accidental behaviour, and hardened a function it found could throw                       |
| 3   | Look for concurrency bugs in the update logic        | Bug Hunter agent           | **Found two real bugs.** A SEV1 could skip its postmortem by being downgraded while open, and stale requests got rule errors instead of conflicts. Both fixed with regression tests |
| 4   | Build the dashboard stats bar                        | Component development      | Correct component reusing existing pieces. I rewrote its labels to match the UI. It also spotted a wrong count on the server, which I fixed                                         |
| 5   | Security review before publishing                    | Security Reviewer agent    | Found that session cookies were being written to the logs. Six fixes, three documented trade-offs                                                                                   |
| 6   | Architecture view for this README                    | Code Graph                 | The graph above                                                                                                                                                                     |

![Bug Hunter findings in Code0](docs/screenshots/code0-3-bug-hunter-findings.png)

What worked best was asking for findings only, never fixes. Code0 reported, I
checked each claim against the code (and twice against library source in
`node_modules`), and then decided what to change. The useful findings were the
ones it marked with exact reproduction steps. The one factual error I caught
was an unverified claim mixed in with otherwise exact references, which is
why I opened every file and line it cited instead of trusting the summary.

I also kept notes on where Code0 itself was hard to use, from setup through
daily use: [docs/CODE0_FRICTION.md](docs/CODE0_FRICTION.md).

## Known limitations

- **No transactions.** An incident update and its timeline event are two
  writes. If the second fails, the change stands without its audit entry and
  the request returns 500; a retry then gets a 409 that says "nothing was
  saved", which is wrong in that one case. The fix is MongoDB transactions,
  which need a replica set. I kept the single-node setup so the project runs
  with one `docker compose` command.
- **A note can be added at the moment an incident closes.** Notes don't carry a
  version (two people adding notes at once shouldn't conflict), so a close that
  commits between a note's check and its write isn't detected. The result is
  one extra timeline entry, not corrupted data.
- **Logging out doesn't revoke the token.** It clears the cookie, but the JWT
  stays valid until it expires (8 hours). A `tokenVersion` on the user would
  allow "sign out everywhere".
- **Registration reveals whether an email exists** (409 "account already
  exists"). This is a deliberate trade-off for an internal team tool. Hiding it
  properly needs email verification.
- **Responders are assigned in the database.** There's no admin screen for
  promoting a reporter; the seed creates two responders.
- **Updates arrive by polling** (every 15 seconds on an incident, 30 on the
  list), not in real time. That's enough for small teams; WebSockets would be
  the next step.
- **Search is a case-insensitive scan of titles.** That's fine for thousands of
  incidents. A text index would be needed beyond that.
- **The demo password is shared and public** so reviewers can sign in. The
  seed script refuses to run against anything but a local database.
