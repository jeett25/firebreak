---
title: checkout runbook
doc_type: runbook
service: checkout
updated: 2026-12-24
---

# checkout runbook

## What it does

Places orders. It is an orchestrator: for one order it calls cart, currency, product-catalog,
payment, shipping and email. Owned by checkout-team. SLO 99.9% availability, p95 under 3 s.

## The one thing to know

**checkout has no fault flag of its own.** There is no way to break checkout directly in this lab.
Every `ServiceHighErrorRate` alert naming checkout is therefore caused by one of its six
dependencies, and the investigation should start downstream rather than in checkout's own code,
metrics or recent changes.

The most common cause by some distance is payment. `paymentUnreachable` is especially misleading:
checkout's calls fail, so checkout's spans carry the error and checkout alerts — while payment
reports nothing at all, because no request ever arrives. A payment service that looks perfectly
healthy is consistent with payment being the problem.

## Confirming the dependency

Take a failing checkout trace and find the deepest span carrying an error. With
`paymentUnreachable` there is often no payment span at all, just a failed outbound call from
checkout, which is the signature of unreachable rather than erroring.

Then check flag state. `paymentFailure` (a percentage) and `paymentUnreachable` (on/off) both
produce checkout error alerts, and they are distinguishable: a percentage flag gives a partial
error rate that tracks the percentage, while unreachable gives a near-total failure of order
placement.

## Fix

Disable the offending flag — `disable_flag(paymentUnreachable)` or `disable_flag(paymentFailure)`.
Reversible, tier 2. Restarting checkout achieves nothing, because checkout is not broken.

## Escalate

Escalate if checkout is failing with every dependency healthy and no flag set.
