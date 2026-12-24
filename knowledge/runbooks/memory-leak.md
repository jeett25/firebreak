---
title: A service is leaking memory
doc_type: runbook
service: general
updated: 2026-12-24
---

# A service is leaking memory

## Symptom

A service's memory grows steadily and does not fall after load drops. Early on there is no error
rate and no latency rise at all, which is what makes this different from every other runbook here:
by the time it shows up in the alerting metrics, it has usually been happening for a while.

## Confirm it

Look at the trend, not the level. A high but flat memory figure is a service with a large cache. A
figure that rises monotonically across restarts of the load generator, and does not fall during
idle periods, is a leak. The shape matters more than the number.

## What it looks like as it gets worse

1. Memory rises; nothing else moves. No alert.
2. Garbage collection gets more frequent and latency starts to rise — on the JVM this shows as p95
   creeping up with p50 unchanged.
3. Allocation starts failing. Only now does the error rate move, and the service may be killed and
   restarted, which resets the memory figure and hides the cause.

That third step is a trap: a service that has just been OOM-killed looks healthy, because its
memory is back to baseline. Check uptime and restart counts before believing a healthy-looking
memory graph.

## Likely causes

1. **`emailMemoryLeak`** — a multiplier flag (10x through 10000x) on the email service. At 10x it
   takes a long time to matter; at 10000x it is minutes.
2. **`valkeyMemoryPressure`** — not a leak in a service but exhaustion in the cache, which surfaces
   as cart errors rather than as email slowness.
3. **`cartMetricCardinalityOverflow`** — unbounded label cardinality, which leaks inside the
   metrics pipeline rather than inside the service. It shows as collector memory growth and
   missing or delayed metrics, which can make every other investigation harder.

## Fix

Turn the flag off. A restart clears the symptom and will be needed if the service is already
degraded, but **restart after turning the flag off, not before** — restarting first destroys the
evidence and the leak simply resumes.

## Escalate

Escalate any memory growth with no flag set. A real leak needs a heap profile, which is not
something any remediation action here can do.
