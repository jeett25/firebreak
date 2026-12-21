# Firebreak

**Work in progress.** Firebreak is a multi-agent incident-response system. AI agents investigate
production alerts, find the root cause with evidence, and propose a fix that runs only after a
human approves it.

Today this repository contains **Sevline**, the incident tracker that serves as Firebreak's
system of record and human UI. The agents are being built on top of it.

- [docs/PROJECT.md](docs/PROJECT.md): full specification, architecture and decisions
- [docs/PROGRESS.md](docs/PROGRESS.md): what is done and what is next

## Run it

You need Docker. `infra/.env` is created with random secrets on the first run.

```bash
make up       # http://localhost
make seed     # optional: wipes the database and loads sample incidents
make dev      # same, with hot reload
make down
```

With sample data, sign in as `priya@sevline.dev` (responder) or `sam@sevline.dev` (reporter),
password `sevline-demo`.

`make lab` also starts the OpenTelemetry Demo, the system Firebreak investigates. It needs about
3 GB of memory for Docker. Break something with `make flag KEY=paymentFailure VALUE=100%` and watch
the alert arrive with `make logs S=firebreak`.
