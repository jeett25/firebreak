---
title: cart runbook
doc_type: runbook
service: cart
updated: 2026-12-24
---

# cart runbook

## What it does

Holds the shopping cart. A .NET service whose only dependency is Valkey, which is both its cache
and its storage. Owned by checkout-team. SLO 99.9% availability, p95 under 1 s.

## Its faults

- **`cartFailure`** is a *percentage* flag: 10%, 25%, 50%, 75%, 90% or 100%. This matters because a
  partial value produces an error rate that sits above the 5% alert threshold while the service is
  plainly still working for most users. An error ratio that parks near a round number — 25%, 50% —
  is a strong hint that this flag is set rather than that something is organically failing.
- **`valkeyMemoryPressure`** is not a cart fault at all, but it surfaces as one, because Valkey is
  cart's only store. cart reports the errors; Valkey is what is wrong.
- **`cartMetricCardinalityOverflow`** does not break cart for users. It floods the metrics pipeline
  with unbounded label cardinality, which shows up as collector memory growth and missing or
  delayed metrics — and can make every *other* investigation harder while it is on, because the
  metrics you are reading may be incomplete.

## Confirm

Check the error ratio and note whether it sits near a round percentage. Check flag state for all
three flags above. If cart is erroring and `cartFailure` is off, look at Valkey before looking at
cart.

## Fix

`disable_flag(cartFailure)` or `disable_flag(valkeyMemoryPressure)`. Tier 2, reversible.

## Escalate

Escalate if cart errors with all three flags off and Valkey healthy.
