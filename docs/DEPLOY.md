# Deploying the public demo

The demo host serves **recorded runs only**. It calls no model, accepts no alerts, holds no API
key, and runs neither the MCP servers nor the remediation service. That is a deliberate security
boundary, not a limitation of the hosting: a public URL that could start an investigation would
accept alerts from strangers and spend real model quota answering them.

What is deployed: Caddy, Sevline (web + API), MongoDB, Postgres, Redis, and Firebreak in replay
mode. Eight containers, about 1.5 GB of memory.

---

## Part 1 — what you do once (about 20 minutes)

### 1. A server

**Oracle Cloud Always Free** is the recommendation: a real VM, permanently free, and ARM
instances there are far larger than this needs. Sign up at `cloud.oracle.com/free`, then:

- Create a **VM instance**, shape `VM.Standard.A1.Flex` (ARM). Ask for **2 OCPU and 12 GB** —
  Oracle reportedly halved the free ARM allowance in June 2026, so if 4/24 is refused, 2/12 is
  the current ceiling and is still roughly eight times what this stack needs.
- Image: **Ubuntu 24.04**.
- Save the **SSH private key** it offers during creation. You cannot download it again.
- Note the instance's **public IP**.

If ARM capacity is unavailable in your region, the two AMD micro instances in the same free tier
work too, though 1 GB of memory each is tight — you would want to drop Redis and accept the
`degraded` line on `/health`.

**Alternatives,** if you would rather not: Hetzner CX22 at about €4/month is simpler and very
reliable, and AWS `t3.small` at about $15/month is worth it only if "deployed on AWS" is the line
you want on a résumé. Nothing in the deploy workflow changes between any of them.

### 2. Open the firewall

Oracle blocks everything by default, in **two** places, and missing the second is the usual
reason a new instance looks dead:

- **Security list:** in the VCN's subnet, add ingress rules allowing TCP **80** and **443** from
  `0.0.0.0/0`.
- **On the instance itself:**

  ```sh
  sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
  sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
  sudo netfilter-persistent save
  ```

### 3. Install Docker

```sh
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER && exit   # log in again for the group to apply
```

### 4. A hostname, for free

HTTPS needs a name, not an IP. **DuckDNS** (`duckdns.org`) gives you one in a minute: sign in with
GitHub, claim a subdomain such as `firebreak`, and point it at the instance's public IP. You get
`firebreak.duckdns.org`, and Caddy will obtain a real certificate for it automatically on first
boot.

A bare IP works too — set `SITE_ADDRESS=:80` and the demo serves plain HTTP. Fine for a quick
look, not for a link on a résumé.

### 5. Four repository secrets

In **Settings → Secrets and variables → Actions**:

| secret | value |
|---|---|
| `DEPLOY_HOST` | the hostname, e.g. `firebreak.duckdns.org` |
| `DEPLOY_USER` | `ubuntu` |
| `DEPLOY_SSH_KEY` | the whole private key from step 1, `BEGIN`/`END` lines included |
| `DEPLOY_ENV` | the block below, with your own values |

```sh
SITE_ADDRESS=firebreak.duckdns.org
CLIENT_ORIGIN=https://firebreak.duckdns.org
JWT_SECRET=<openssl rand -hex 32>
WEBHOOK_SECRET=<openssl rand -hex 32>
POSTGRES_PASSWORD=<openssl rand -hex 24>
```

Generate the three secrets with `openssl rand -hex 32`. They are new secrets for the demo host —
do **not** reuse the ones in `infra/.env`, which are the development machine's.

---

## Part 2 — the deploy

Run the **Deploy** workflow from the Actions tab. It builds three images, pushes them to GHCR
tagged with the commit SHA, copies the compose file and the read-only bundle, starts everything,
waits for every healthcheck, and then checks from the outside that `/` and `/api/health` answer
200 and that `/agent/*` still refuses an anonymous caller.

### First boot only: seed and load the replays

```sh
ssh ubuntu@firebreak.duckdns.org
cd ~/firebreak

# Demo accounts and sample incidents
docker compose -f docker-compose.prod.yml --env-file .env.prod \
  exec -e NODE_ENV=development sevline-api node scripts/seed.js

# The recorded investigations, from the committed documents
for f in deploy/replays/*.json; do
  docker compose -f docker-compose.prod.yml --env-file .env.prod \
    cp "$f" "firebreak:/tmp/$(basename "$f")"
  docker compose -f docker-compose.prod.yml --env-file .env.prod \
    exec -T firebreak python -m firebreak.replays import "/tmp/$(basename "$f")"
done
```

### Rolling back

Re-run the workflow with an earlier commit in the `ref` input. Images are tagged by SHA, so the
previous version is already in the registry.

---

## Notes

- **Demo accounts are public.** `priya@sevline.dev` / `sevline-demo` is a responder, so a visitor
  can approve an action on a *seeded* incident. Nothing can reach the target system from this
  host — the remediation service is not deployed and `REMEDIATION_A2A_URL` is empty — so an
  approval records a decision and goes no further. If you would rather nobody could click it, seed
  only the reporter account.
- **What survives a redeploy:** the volumes. Mongo, Postgres and Caddy's certificates persist, so
  seeding and importing are first-boot steps only.
- **Memory:** about 1.5 GB in use. Mongo is capped at a 0.25 GB cache and Redis persists nothing.
- The demo was rehearsed in full on the development machine under a separate compose project
  before this document existed. If something here does not work, the rehearsal is the thing to
  repeat: `make deploy-bundle`, then bring `docker-compose.prod.yml` up with a local `.env`.
