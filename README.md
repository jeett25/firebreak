# Firebreak

**Work in progress.** Firebreak is a multi-agent incident-response system. AI agents investigate
production alerts, find the root cause with evidence, and propose a fix that runs only after a
human approves it.

Today this repository contains **Sevline**, the incident tracker that serves as Firebreak's
system of record and human UI. The agents are being built on top of it.

- [docs/PROJECT.md](docs/PROJECT.md): full specification, architecture and decisions
- [docs/PROGRESS.md](docs/PROGRESS.md): what is done and what is next

## Run Sevline locally

You need Node 22+ and Docker.

```bash
npm install
cp apps/sevline-api/.env.example apps/sevline-api/.env   # set JWT_SECRET: openssl rand -hex 32
docker compose up -d mongo
npm run seed      # wipes the local database and loads demo data
npm run dev       # API on :4000, web on http://localhost:5173
```

Sign in as `priya@sevline.dev` (responder) or `sam@sevline.dev` (reporter), password
`sevline-demo`.
