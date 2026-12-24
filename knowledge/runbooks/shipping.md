---
title: shipping runbook
doc_type: runbook
service: shipping
updated: 2026-12-24
---

# shipping runbook

## What it does

Calculates shipping cost and produces labels. A Rust service that gets quotes from the quote
service (PHP). Owned by logistics-team. SLO 99.5% availability, p95 under 2 s.

## The one thing to know

**`intlShippingSlowdown` (5 s or 10 s) only affects international addresses.** Because only a
subset of requests are slow, the latency shows in p95 and is invisible in p50 — and if the share of
international orders is small enough, it may not reach p95 either while still being plainly broken
for the customers affected. A latency complaint that the metrics do not support is worth taking
seriously here rather than dismissing.

Compare p50 against p95 and, if you can, split by destination. A gap between the two percentiles
with no gap in the error rate is the signature.

## The dependency worth remembering

shipping depends on quote, which has no fault flag and no alert rule of its own. If shipping is
slow with `intlShippingSlowdown` off, look at the quote spans inside a shipping trace: quote cannot
tell you it is unwell, so shipping's traces are the only place its behaviour is visible.

## Confirm

p50 against p95 over five minutes. Flag state for `intlShippingSlowdown`. Then quote's span
durations within shipping traces.

## Fix

`disable_flag(intlShippingSlowdown)`. Tier 2, reversible.

## Escalate

Escalate if shipping is slow with the flag off and quote's spans fast.
