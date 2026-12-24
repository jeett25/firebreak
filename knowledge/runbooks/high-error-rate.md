---
title: A service is failing requests
doc_type: runbook
service: general
updated: 2026-12-24
---

# A service is failing requests

## Symptom

`ServiceHighErrorRate` fires when more than 5% of a service's server spans carry
`STATUS_CODE_ERROR` over two minutes, sustained for one minute. The alert names the service whose
spans are failing — which is not necessarily the service that is broken.

## Confirm it is real

Check the error ratio over a longer window than the alert uses. The rule evaluates over two
minutes, so a brief spike can trip it and then clear:

```
sum by (service_name) (rate(traces_span_metrics_calls_total{span_kind="SPAN_KIND_SERVER", status_code="STATUS_CODE_ERROR"}[5m]))
/
sum by (service_name) (rate(traces_span_metrics_calls_total{span_kind="SPAN_KIND_SERVER"}[5m]))
```

If the five-minute number is well under 5% while the alert is firing, the spike has passed. Note
that in the first minutes after the lab starts, every service reports a high error ratio from a
tiny number of requests; that is warm-up, not an incident.

## Decide whether it is this service or a dependency

This is the step that matters most and the one most often skipped. An error rate on a service that
*calls* other services usually belongs to one of them.

1. List what the service depends on (`service-catalog.yaml`, or the observed graph in Jaeger).
2. Ask whether those dependencies are also alerting. Simultaneous alerts on several services
   usually mean one shared dependency, not several independent faults.
3. Look at a failing trace and find the span where the error first appears. The deepest span with
   an error is the origin; everything above it is propagation.

Two services are worth knowing by heart. **checkout has no fault flag of its own**, so an error
rate there always comes from a dependency, most often payment. **frontend calls seven services**,
so it is the most common bystander.

## Likely causes, in the order they are worth checking

1. **A feature flag.** In this lab it is the most common cause by a wide margin. Check what changed
   recently, and check flag state directly. `cartFailure`, `paymentFailure` and
   `productCatalogFailure` all produce exactly this symptom.
2. **A recent deploy or config change** to the service or a dependency.
3. **A dependency being unreachable** rather than erroring — `paymentUnreachable` is the example.
   The failing service reports errors; the broken one reports nothing at all, because no request
   arrives. A dependency that is silent is as suspicious as one that is erroring.
4. **Resource exhaustion** in a backing store, such as `valkeyMemoryPressure` behind cart.

## Fix

If a flag caused it, turning the flag off is the fix, and it is reversible — that is why it is a
tier 2 action rather than a tier 3. If a deploy caused it, roll back. Do not restart a service to
clear an error rate caused by a flag or a dependency: it will come back, and you will have lost
the evidence in the process.

## Escalate

Escalate if the error rate is above 5% with no recent change, no flag set, and no failing
dependency. That combination means the cause is not in the lab's injectable set and needs a human.
