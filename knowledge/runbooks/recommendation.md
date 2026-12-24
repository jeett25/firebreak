---
title: recommendation runbook
doc_type: runbook
service: recommendation
updated: 2026-12-24
---

# recommendation runbook

## What it does

Recommends products. A Python service that reads product-catalog and caches the results. Owned by
ml-team. SLO 99.5% availability, p95 under 2 s — the loosest of the alerting services, because
recommendations are not on the critical path for buying anything.

## The one thing to know

Its cache is what keeps it healthy when product-catalog is not. **`recommendationCacheFailure`
turns every request into a catalog read**, which does two things: it makes recommendation slow or
failing, and it amplifies any existing catalog problem by multiplying the load on it. So a cache
failure here can look like a product-catalog fault, and a product-catalog fault is made
considerably worse by it.

When both recommendation and product-catalog are alerting, the direction of causation is worth
establishing rather than assuming. Check which one moved first, and check whether the catalog's
request rate jumped — a jump means the cache stopped absorbing reads.

## Confirm

Check flag state for `recommendationCacheFailure`. Check product-catalog's p95 and error ratio,
since recommendation degrades when the catalog is slow regardless of its own health. Compare the
two services' start times.

## Fix

`disable_flag(recommendationCacheFailure)`, or fix the catalog if that is the real cause. Tier 2,
reversible. After re-enabling the cache, expect a short period of continued slowness while it
refills.

## Escalate

Escalate if recommendation fails with its flag off and product-catalog healthy.
