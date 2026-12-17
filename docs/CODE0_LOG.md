# How I used Code0

Each entry records what I asked Code0 to do, what it produced, what I checked
myself, and what ended up in the code.

<!--
Template per activity:

## N. Title
**Goal:**
**What I asked:**
**What Code0 did:**
**What I verified myself:**
**Outcome:** (commit / files changed)
-->

## 1. Tracing a status change end to end (Chat)

**Goal:** Before adding more code, check that I understood the most important
request in the app, a status change, and that it really goes through
validation, permissions and the concurrency check in the order I intended.

**What I asked:** "Explain how a status change request flows from the route to
the database in this project, including validation, permission checks and the
concurrency check. Reference the exact files and functions."

**What Code0 did:** It traced `POST /api/incidents/:id/transitions` through ten
steps: the client button, router mount, `requireAuth`, `requireRole`, Zod
validation, controller, `checkTransition`, `casUpdate`, the timeline write and
the error handler. It cited a file and line for each step.

**What I verified myself:**

- I opened every one of the 23 file:line references. All 23 point to the
  function or statement described.
- It correctly explained why `casUpdate` checks the version twice: the
  in-memory comparison is only an early exit, and the version in the
  `findOneAndUpdate` filter is the real guard.
- **It got one thing wrong:** it said the missing transaction is documented "in
  the README's Known limitations". No README existed yet. It took a code comment
  that points to a planned README as evidence that the README exists.
- **It found one useful gap:** any responder can change status, not only the
  incident commander. That was intentional (an absent commander must not block
  the response), but the reason wasn't written down anywhere.

Screenshots: [question](screenshots/code0-1-chat-question.png), [answer](screenshots/code0-1-chat-answer.png)

**Outcome:** No code changes. I recorded the "any responder can act" rule as a
design decision in the README, and wrote the known-limitations section the
comment refers to.

## 2. Unit tests for the workflow rules (Test Writer agent)

**Goal:** The status rules in `shared/src/incident.js` are used by both the
server and the UI, but they were only tested indirectly through API tests. I
wanted them covered on their own, including the edge cases.

**What I asked:** Use the Test Writer agent to write Vitest unit tests for
`checkTransition` and `isPostmortemComplete`, covering every allowed and
disallowed transition, the commander rule, the postmortem rule and the closed
state, and wire them into `npm test` without changing any source files.

**What Code0 did:** The lead agent read the existing server tests to match
their style, then handed the work to the Test Writer specialist. That report
came back cut off partway through the file, so the lead agent recovered the
full file from the specialist's transcript. It produced
`shared/tests/incident.test.js` (90 tests), added a `test` script and `vitest`
to `shared/package.json`, and ran lint, Prettier and the full suite. About 5–7
minutes in total.

**What I verified myself:**

- I read all 266 lines. The cases are generated from the `TRANSITIONS` table,
  so they can't drift from it. The arithmetic checks out: 5 × 5 = 25 pairs,
  7 allowed and 18 disallowed.
- The fixture deliberately satisfies the commander and postmortem rules, so a
  failing transition test can only be caused by the table. That's a good
  design.
- I removed one duplicated test: self-transitions were already covered by the
  disallowed pairs and by a table check.
- I removed one test that contradicted Code0's own reasoning. It asserted that
  an unknown severity such as `SEV9` can be closed with no postmortem. Code0
  had chosen not to lock in another behaviour that only exists because Zod
  rejects bad input, and then locked in exactly that kind of behaviour here.
- Code0 pointed out that `isPostmortemComplete({ summary: 5 })` throws a
  `TypeError`. Rather than leave it, I changed the function to check that both
  fields are non-empty strings, and added a test for non-string fields.

Screenshots: [hand-off to Test Writer](screenshots/code0-2-test-writer-handoff.png), [result](screenshots/code0-2-test-writer-result.png)

**Outcome:** The shared rules have their own test suite, run by the root
`npm test` and by CI. One small hardening fix went into `isPostmortemComplete`.

## 3. Hunting concurrency bugs (Bug Hunter agent)

**Goal:** The compare-and-set update (`casUpdate`) is the part of the backend I
was least sure about. I wanted an adversarial review of it and of everything
that calls it, with no code changes, so I could judge each finding myself.

**What I asked:** Use the Bug Hunter agent to look for bugs, race conditions or
edge cases in `casUpdate` and its callers. Report only.

**What Code0 found, and what I decided:**

1. **A SEV1 could skip its postmortem by being downgraded while still open.**
   The severity lock only applied once an incident was resolved, but the
   postmortem rule looked at the severity at the moment of closing. So: SEV1,
   then monitoring, then edit to SEV4, then resolve, then close with no
   postmortem. **Real, and the most serious finding.** I confirmed it by reading
   `updateIncident` and `checkTransition` together, and the UI made it easy
   (the severity picker stayed enabled until resolution). **Fix:** incidents now
   store a `peakSeverity` that only ever moves towards more severe, and the
   postmortem rule uses it. Re-triaging severity is still allowed (a legitimate
   need), but it no longer cancels the postmortem. I added a regression test
   that runs the exact steps above, plus unit tests for `moreSevere` and
   `peakSeverityOf`.
2. **Stale requests were reported as rule errors instead of conflicts.** Rule
   checks ran on fresh data before the version check, so if Alice had already
   moved an incident to identified, Bob's identical stale request failed with
   "Cannot move from identified to identified" (422) instead of "someone else
   changed this" (409). The UI's conflict notice never appeared. **Real.** It
   also made one of my tests timing-dependent. **Fix:** every write path now
   calls `assertCurrent(incident, version)` right after loading the incident,
   before any rule check. I added a deterministic test: a stale replay must
   return 409. The two-requests-at-once test can no longer flake, because
   either ordering now ends in 200 + 409.
3. **A note can land on an incident in the instant it's being closed.** Notes
   don't carry a version, so a close committed between the note's status check
   and its insert isn't detected. **Real but minor** (one extra timeline row,
   no corrupted state). I documented it as a known limitation instead of adding
   versions to notes, which would make two people adding notes at once conflict
   with each other for no good reason.
4. **If the timeline write fails after the incident write, the retry says
   "Nothing was saved".** The incident has changed, but the retry with the old
   version gets a 409. **Real**, and it comes from the same missing
   transaction. Documented in known limitations; the proper fix is MongoDB
   transactions, which need a replica set.
5. **Minor notes on `casUpdate`:** a null result can't tell "version moved" from
   "document deleted". This is harmless because nothing deletes incidents.
   Its in-memory pre-check became redundant once `assertCurrent` existed, so I
   removed it.

**What I verified myself:** I read the code behind findings 1 and 2 before
touching anything, wrote failing-scenario tests for both, and ran the full
suite. I also checked its "ruled out" list (mass assignment through `$set`, an
empty `$set`, `transition` not calling `assertNotClosed`), and its reasoning
holds for each.

Screenshots: [Bug Hunter reading the code](screenshots/code0-3-bug-hunter-running.png), [findings](screenshots/code0-3-bug-hunter-findings.png)

**Outcome:** Two real bugs fixed with regression tests, and two limitations
documented honestly. This was the most valuable Code0 session in the project.

## 4. Building the dashboard stats bar (component development)

**Goal:** Add a summary row above the incident list showing open incidents by
severity, postmortems still owed, and average times to acknowledge and resolve.
The API (`/api/stats`) and the data hook (`useStats`) already existed; the
component didn't.

**What I asked:** Create `StatsBar.jsx` using the existing hook, badges and
formatting helpers. Handle loading and error states, use only the existing
design tokens, and render it above the filters without touching other files.

**What Code0 did:** It built the component in about 2 minutes, reusing
`SeverityBadge`, `formatDuration` and the `panel` style. It took the 30-day
window from the API response instead of hard-coding it, kept zero counts muted
so the row doesn't shift as numbers change, and checked that the client still
builds. It also pointed out, without changing it, that the server's "awaiting
postmortem" count included incidents that already had a complete postmortem.

**What I verified myself:**

- I read the component. Reuse and the loading and error states are correct, and
  only the two requested files changed.
- I changed the labels. It used tracked all-caps labels and `MTTA · 30d`, which
  clash with the rest of the UI (sentence case, no unexplained acronyms). They
  now read "Average time to acknowledge … to resolve", with "Last 30 days"
  shown once.
- I confirmed the server bug it flagged: the aggregation matched every
  resolved SEV1/SEV2. I narrowed it to incidents without a complete postmortem
  and extended the stats test to cover the count dropping to zero once a
  postmortem is saved.

Screenshot: [result](screenshots/code0-4-statsbar-result.png)

**Outcome:** New `StatsBar` component on the incidents page, plus a server fix
for a metric that would have shown the wrong number on the dashboard.

## 5. Security review (Security Reviewer agent)

**Goal:** Get an outside review of authentication, sessions, rate limiting,
authorization and validation before publishing the repository.

**What I asked:** Use the Security Reviewer agent to review `server/` and the
shared Zod schemas, rank findings with an exploit scenario for each, list what
it ruled out, and change nothing.

**What Code0 found, and what I did:**

| #   | Finding                                                                                                                                           | Verdict                                                                                                                                           | Action                                                                                                                                                                                   |
| --- | ------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Request logs contained the session cookie, so anyone with log access could take over a session                                                    | **Real, high.** I confirmed it in `pino-std-serializers` (headers are copied verbatim), and my own dev terminal had been printing request headers | Logger now redacts `cookie`, `authorization` and `set-cookie`. Verified by logging a fake request and checking the cookie is gone                                                        |
| 2   | Rate limit keyed on the socket IP: behind a proxy every user shares one bucket, so 20 bad logins lock everyone out. Only auth routes were limited | **Real** once deployed                                                                                                                            | `TRUST_PROXY` setting (hop count, default 0) and a general `/api` limiter                                                                                                                |
| 3   | Seed script drops the database without checking where it's pointed                                                                                | **Real**                                                                                                                                          | Seed refuses to run in production or against a non-local URI unless explicitly allowed. The shared demo password stays on purpose so reviewers can sign in; it's documented as demo-only |
| 4   | Registration reveals whether an email has an account (409)                                                                                        | Real                                                                                                                                              | **Accepted trade-off**, documented: an internal team tool benefits from a clear "account exists" message. A fix needs email confirmation                                                 |
| 5   | No per-account login limit, so a distributed guessing attack never trips the IP limit                                                             | **Real**                                                                                                                                          | Added a second login limiter keyed on email (10 per 15 min)                                                                                                                              |
| 6   | Logout doesn't revoke the JWT; it stays valid for up to 8 hours                                                                                   | Real                                                                                                                                              | Documented as a known limitation (fix: a `tokenVersion` on the user)                                                                                                                     |
| 7   | `jwt.verify` doesn't pin the algorithm                                                                                                            | Not exploitable today (the agent checked the library)                                                                                             | Pinned to HS256 anyway. Also removed the unused `role` claim from the token, since roles are always read from the database                                                               |
| 8   | `?page=1e308` passes validation                                                                                                                   | Real, minor                                                                                                                                       | Capped at 10,000, with a test                                                                                                                                                            |
| 9   | `NODE_ENV=test` in a real deployment silently disables rate limits and weakens hashing                                                            | Real, hardening                                                                                                                                   | One `isTest` flag from validated config used everywhere, with a startup warning outside the test runner                                                                                  |
| 10  | Error messages echo field and route names                                                                                                         | Informational                                                                                                                                     | No change                                                                                                                                                                                |

**What I verified myself:** I read the library source for #1, confirmed that
no `trust proxy` setting existed (#2), checked the raw `process.env` read in
the old limiter (#9) and the uncapped `page` (#8), and checked its "ruled out"
list against the code. Its claims that Zod strips unknown keys (so the role
can't be forged at registration) and that Express 5 forwards async errors are
both correct.

Screenshot: [security review](screenshots/code0-5-security-review.png)

**Outcome:** Six fixes in one commit. Three items are documented as
deliberate trade-offs or known limitations instead of being quietly ignored.

## 6. Checking the architecture against the code graph (Code Graph)

**Goal:** I wanted an architecture picture for the README. More importantly, I
wanted to check that the dependencies really point the way I designed them:
`shared` used by both sides and depending on neither, and the server layered
routes → middleware → controllers → services → models.

**What I did:** After pushing the repository to GitHub (Code0 needs a remote
before a repo can join the team graph), I let Code0 index it and opened the
Graph tab in module view.

**What I verified myself:**

- `shared/src` sits between the two clusters. The arrows come from both server
  (`routes`, `services`, `models`) and client (`components`, `pages`) into
  `shared`, and none leave it. That matches the imports: the schemas are used
  by routes and forms, the rules by services and the actions panel, and the
  enums by models.
- `client/src/api` has no edge to `shared`, which is correct: the API hooks only
  move data and don't apply rules.
- `scripts` points at `models`, `services`, `config` and `lib`. That's the seed
  script, which reuses `hashPassword` from the auth service instead of
  duplicating it.
- The client and server clusters are connected only through `shared`, so
  nothing in the client imports server code.

Screenshot: [module graph](screenshots/code0-graph.png)

**Outcome:** The graph confirmed the intended dependency direction, and it's
the architecture image in the README.
