# Hosting: where the demo runs, and how to move or retire it

The public demo runs on a Google Cloud VM, paid from a 90-day $300 trial credit that
started **2026-12-30**. This document is written for the day that credit runs out, or for
whenever the demo needs to move. It is deliberately explicit: hand it to Claude along with
"read docs/HOSTING.md and do X" and it should have everything it needs.

| | |
| --- | --- |
| URL | https://firebreak.duckdns.org |
| Provider | Google Cloud, project `firebreak-519313` |
| Instance | `firebreak`, zone `us-central1-c`, `e2-medium` (2 vCPU, 4 GB) |
| Disk | 30 GB `pd-standard`, auto-delete on |
| OS | Ubuntu 24.04 LTS, x86_64 |
| SSH | `ssh -i ~/.ssh/firebreak_gcp ubuntu@<external-ip>` |
| DNS | DuckDNS, subdomain `firebreak`, pointed at the external IP |
| TLS | Let's Encrypt via Caddy, renews itself |
| Mode | `DEMO_MODE=replay` -- recorded runs only, no models, no live actions |

## The deadline that matters

**Around 2026-03-20** (day 80), do one of the three things below. If nothing is done, the
trial ends, Google suspends the project, the VM stops and the demo link dies. After a
further 30 days the resources are deleted. Google will not charge the card without an
explicit upgrade, so the risk here is a dead link, not a bill.

Set a calendar reminder. It is the only safety mechanism.

## Option A -- stay on Google, free forever (recommended)

Downsize to `e2-micro`, which is in the Always Free tier in `us-central1`. The stack fits:
`DEMO_MODE=replay` never calls retrieval, so the ONNX models never load, and Firebreak is a
read-only API over Postgres.

```sh
# 1. Upgrade to a paid billing account in the console. Required to keep ANY resource,
#    including a free-tier one, past the trial. Free-tier usage still bills at zero.
# 2. Resize. The disk and all data survive.
gcloud compute instances stop firebreak --zone=us-central1-c
gcloud compute instances set-machine-type firebreak --zone=us-central1-c --machine-type=e2-micro
gcloud compute instances start firebreak --zone=us-central1-c
```

Then, because 1 GB is tight, add swap **before** starting the stack:

```sh
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

**The external IP changes when a VM stops.** Afterwards, update DuckDNS with the new
address and re-point the `DEPLOY_HOST` secret if it holds an IP rather than the hostname.
Caddy re-validates the certificate automatically once DNS is correct.

Keep a budget alert set. Unlike an un-upgraded Oracle account, a paid Google account has no
hard ceiling: overages bill for real.

## Option B -- move to Oracle Always Free

Oracle's free ARM allowance (up to 4 OCPU / 24 GB) is far better hardware than anything
Google gives away, and it never expires. The catch is capacity: on 2026-12-29/30 this
project tried **193 times over 22 hours** across three shape configurations and every single
attempt returned `Out of host capacity` in `ap-mumbai-1`. The tenancy was not the
constraint -- 41 A1 cores were available and 0 used. The region simply had no free hardware,
on both the ARM and x86 fleets.

The retry script that was used is kept at `~/.oracle-retry/launch.sh` on the development
machine. It rotates all three free shapes, backs off 20 minutes on a 429, and writes
`~/.oracle-retry/SUCCESS.json` when one lands. Restart it with `nohup ~/.oracle-retry/launch.sh &`.

Two things to know before trying again:

- The home region cannot be changed, and Always Free resources exist only in it. Subscribing
  to another region does not extend the allowance.
- Oracle may reclaim an Always Free instance idle for 7 days. A demo nobody visits can be
  taken back.

If an instance does land, the move is: add swap if it is small, install Docker, point
DuckDNS at the new IP, update `DEPLOY_HOST` and `DEPLOY_SSH_KEY`, run the Deploy workflow,
then seed and import as in "Rebuilding from nothing" below. The images are multi-arch, so
an ARM host needs no rebuild.

## Option C -- retire the demo

Delete the VM, delete the DuckDNS subdomain, and remove the live link from `README.md`.
Nothing else in the repository depends on the demo existing. Prefer this to leaving a dead
link in a README a recruiter is reading.

## Rebuilding from nothing

There is no backup and none is needed: the VM holds no original data. Everything comes from
GitHub, and a full rebuild is about fifteen minutes.

1. Create a VM: Ubuntu 24.04, 30 GB `pd-standard`, allow HTTP and HTTPS, and paste
   `~/.ssh/firebreak_gcp.pub` as the SSH key. **Google reads the comment at the end of the
   key as the Linux username**, which is why that file's comment is `ubuntu`.
2. Install Docker and the compose plugin from Docker's apt repository. Create `~/firebreak`.
3. Point DuckDNS at the new external IP.
4. Set four repository secrets: `DEPLOY_HOST` (the hostname), `DEPLOY_USER` (`ubuntu`),
   `DEPLOY_SSH_KEY` (the private key), `DEPLOY_ENV` (the five variables in
   `infra/.env.prod.example`, with three secrets generated fresh by `openssl rand -hex 32`).
5. Run the **Deploy** workflow from the Actions tab.
6. Seed and import, which are first-boot steps only -- the volumes survive later redeploys:

```sh
cd ~/firebreak
DC="docker compose -f docker-compose.prod.yml --env-file .env.prod"
$DC exec -T -e NODE_ENV=development sevline-api node scripts/seed.js
for f in deploy/replays/*.json; do
  $DC cp "$f" "firebreak:/tmp/$(basename "$f")"
  $DC exec -T firebreak python -m firebreak.replays import "/tmp/$(basename "$f")"
done
```

## Things that have already caught us once

- **GCP reads the SSH key comment as the username.** Oracle ignores it. A key ending
  `ssh-key-2026-12-29` creates a user of that name and the deploy then fails on `ubuntu`.
- **DuckDNS pre-fills its IP box with the IP you are browsing from**, so clicking "update
  ip" without editing it publishes your home address rather than the server's.
- **The console's monthly estimate ignores Always Free credits.** An e2-micro shows about
  $6/month and still bills zero. The disk line showing $0.00 is the giveaway.
- **The boot disk type defaults to Balanced**, which is billed. Standard is the free one.
- **Images were amd64-only until 2026-12-30.** They are multi-arch now, and the Deploy
  workflow fails if a published manifest lists fewer than two architectures.
- **The deploy's outside-in check must use https** once a hostname is set, because Caddy
  answers plain http with a 308.

## What is deliberately not deployed

The remediation service, the MCP servers, the OpenTelemetry Demo lab and every model API key.
`docker-compose.prod.yml` hardcodes `DEMO_MODE=replay` and an empty `REMEDIATION_A2A_URL`, so
no deploy can accidentally give the public demo the ability to call a model or change
anything. Running the agents live would mean putting API keys on a public box, which is a
separate decision, not a configuration change.
