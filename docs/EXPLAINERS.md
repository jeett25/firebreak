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
