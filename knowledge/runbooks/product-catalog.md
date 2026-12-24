---
title: product-catalog runbook
doc_type: runbook
service: product-catalog
updated: 2026-12-24
---

# product-catalog runbook

## What it does

Serves product data. Read by frontend, checkout and recommendation; depends on nothing. Owned by
catalog-team. SLO 99.9% availability, p95 under 500 ms — the tightest latency SLO in the shop,
because three services wait on it.

## The one thing to know

A fault here fans out. Because three services read it, expect **simultaneous alerts on frontend,
checkout and recommendation**, and treat that pattern as a signal in itself: several services
alerting at once with one common dependency is one fault, not three.

## Its two faults behave quite differently

- **`productCatalogLockContention`** raises p95 into the tens of seconds while the error rate stays
  low at first. Latency alerts therefore arrive before error alerts, and callers may show errors
  from timing out before product-catalog shows any errors of its own. Observed in practice: p95
  went from about 150 ms to 15 s within ten minutes, with the error ratio still under 4%.
- **`productCatalogFailure`** (on/off) makes it return errors directly. Error alerts arrive first
  and latency may barely move.

Which alert fired first is therefore diagnostic, and worth checking before anything else.

## Confirm

Compare p95 against the 500 ms SLO over five minutes, and check the error ratio separately. Then
check flag state and flag history — the time a flag was turned on, compared against the time the
metric began to move, is usually the strongest single piece of evidence in the whole
investigation.

## Fix

`disable_flag(productCatalogLockContention)` or `disable_flag(productCatalogFailure)`. Tier 2,
reversible. Verify by watching p95 return toward 500 ms and the callers' alerts clear.

## Escalate

Escalate if latency is high with no flag set; lock contention with nothing injected would be a real
bug.
