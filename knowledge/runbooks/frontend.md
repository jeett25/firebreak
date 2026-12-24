---
title: frontend runbook
doc_type: runbook
service: frontend
updated: 2026-12-24
---

# frontend runbook

## What it does

The shop UI and its API routes. Every user request enters here, and it fans out to seven services:
ad, cart, checkout, currency, product-catalog, recommendation and shipping. Owned by web-team.
SLO 99.5% availability, p95 under 5 s.

## The one thing to know

**frontend is the most common bystander in this shop.** It depends on more services than anything
else, so it alerts for other people's faults more often than for its own. An error rate or latency
rise on frontend with no fault in frontend itself almost always means one of those seven is
failing — check them before looking at frontend's code or recent changes.

A useful corollary: if frontend alerts *alone*, with all seven dependencies quiet, the fault
probably is in frontend. If frontend alerts *alongside* others, find what they share.

## Its own faults

- **`imageSlowLoad`** (5 s or 10 s) delays image loading. Latency, no errors, and the added delay
  is suspiciously round.
- **`webInteractionSlowdown`** (300k, 600k, 1200k) slows browser-side interaction. It affects what
  the user feels more than what the server spans show, so it can be real while server p95 looks
  fine.
- **`loadGeneratorFloodHomepage`** is not a frontend bug but a traffic surge, which makes frontend
  and everything under it slow at once. Distinguishable by request rate: a flood raises the request
  rate, whereas every other fault leaves it flat.

## Confirm

Check the request rate first — it separates a flood from a fault in one query. Then check whether
the dependencies are alerting, and only then look at frontend itself.

## Fix

Disable the flag. For a flood, the fix is to stop the flood rather than to scale frontend.

## Escalate

Escalate if frontend is failing alone with no flag set and all dependencies healthy.
