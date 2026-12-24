---
title: A service is slow
doc_type: runbook
service: general
updated: 2026-12-24
---

# A service is slow

## Symptom

`ServiceHighLatency` fires when p95 server-span duration is above 5000 ms over two minutes,
sustained for five minutes. The threshold is deliberately loose: on an 8 GB laptop a healthy shop
often sits at a p95 of two to four seconds, so a tighter threshold would alert constantly.

## Confirm it is real

```
histogram_quantile(0.95, sum by (service_name, le) (rate(traces_span_metrics_duration_milliseconds_bucket{span_kind="SPAN_KIND_SERVER"}[5m])))
```

Compare p50 against p95. **If p50 is normal and p95 is not, the slowness affects a subset of
requests** — a particular code path, a particular kind of input, or a lock that only some requests
contend for. `intlShippingSlowdown` behaves exactly this way: only international addresses are
slow, so p50 never moves.

## Decide whether it is this service or a dependency

Latency propagates upward more readily than errors do: a slow dependency makes every caller slow,
and the callers alert first because they are the ones being watched. Take a slow trace and read
the span durations down the tree. The span that is slow *and whose children are fast* is where the
time is being spent. If a service's own span is slow but all its children are fast, the problem is
in that service.

## Likely causes

1. **Lock contention.** `productCatalogLockContention` raises p95 into the tens of seconds while
   the error rate stays low at first. Latency alerts arrive well before error alerts.
2. **A slow dependency.** Follow the trace down. Remember that `product-catalog` is read by
   frontend, checkout and recommendation, so a fault there produces three latency alerts at once.
3. **CPU or garbage collection.** `ad` is the only JVM service; `adHighCpu` and `adManualGc` raise
   latency with no errors at all.
4. **A deliberate delay flag.** `imageSlowLoad`, `aiSlowResponse` and `intlShippingSlowdown` are
   all configured in seconds, so the latency they add is suspiciously round — a p95 that lands
   near exactly 5 s or 10 s is a strong hint that a flag is set rather than that something is
   organically slow.

## Fix

Turn the flag off, or roll back the change. Scaling up a service that is slow because it is
waiting on a lock or a dependency will not help and may make contention worse.

## Escalate

Escalate if p95 is high, p50 is normal, no flag is set and no dependency is slow. That points at a
specific slow code path, which needs a profile rather than a remediation action.
