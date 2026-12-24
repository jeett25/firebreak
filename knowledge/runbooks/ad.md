---
title: ad runbook
doc_type: runbook
service: ad
updated: 2026-12-24
---

# ad runbook

## What it does

Serves ads on the product page. Called by frontend; depends on nothing. Owned by ads-team. SLO
99.0% availability — the loosest in the shop, because a missing ad does not stop anyone buying
anything.

## The one thing to know

**ad is the only JVM service**, which makes it the only place where garbage collection and heap
behaviour are worth investigating. Two of its three faults are JVM-shaped and produce latency with
no errors at all:

- **`adHighCpu`** saturates the CPU. Latency rises across the board, p50 and p95 together.
- **`adManualGc`** forces garbage collection repeatedly. Latency rises in a sawtooth, and p95 moves
  much more than p50 because the pauses hit a subset of requests.
- **`adFailure`** (on/off) is the straightforward one: it returns errors.

So the p50-versus-p95 shape distinguishes the two latency faults from each other, which is unusual
— in most services it only tells you whether a subset of requests is affected.

## Why its alerts are often ignorable

ad is not on the purchase path. A failing ad service degrades the product page and nothing else, so
an ad alert during an incident elsewhere is usually a symptom of shared pressure rather than a
thing to fix. Check whether anything else is alerting before spending effort here.

## Confirm

Error ratio and p95 separately, since its faults split cleanly between the two. Flag state for all
three flags.

## Fix

`disable_flag(adFailure)`, `disable_flag(adHighCpu)` or `disable_flag(adManualGc)`. Tier 2,
reversible. A restart also clears the JVM faults but is tier 3 and unnecessary.

## Escalate

Escalate if ad is unwell with all three flags off.
