---
title: Feature flags are the usual cause
doc_type: runbook
service: general
updated: 2026-12-24
---

# Feature flags are the usual cause

## Why this document exists

In this lab, a feature flag is the cause of nearly every incident, because the flags *are* the
fault-injection mechanism. That makes flag state the highest-yield thing to check and the first
thing worth checking — ahead of recent deploys, ahead of resource metrics, ahead of reading code.

Treat this as a property of the lab, not a law of production. In a real system a flag is one
candidate among many; here it is the candidate.

## How to check

Ask for active flags first: that is one query and it either names the culprit or rules out the
entire category. If a flag is set, get its history — **the time it changed, compared against the
time the metric started moving, is usually the strongest single piece of evidence available.** A
flag turned on 78 seconds before a latency spike is close to conclusive; one turned on three hours
earlier probably is not the cause of something that started five minutes ago.

## Reading the variant

Several flags are not simple on/off, and the variant tells you what to expect:

- **Percentages** (`cartFailure`, `paymentFailure`: 10% to 100%) produce an error rate that tracks
  the percentage. An error ratio parked near a round number is a strong hint.
- **Durations** (`imageSlowLoad`, `intlShippingSlowdown`, `aiSlowResponse`: 5 s or 10 s;
  `kafkaQueueProblems`: 1 s, 3 s, 5 s) add that much delay. Latency landing near exactly 5 s or
  10 s is suspiciously round — organic slowness is not a round number.
- **Multipliers** (`emailMemoryLeak`: 10x to 10000x) change how fast something degrades rather than
  whether it does, so a low multiplier can be set for a long time before anything is visible.

A flag whose name matches the symptom but whose variant is `off` is not the cause, however
tempting. Check the value, not just the name.

## The flags, by what they do

- **Return errors:** `adFailure`, `cartFailure`, `paymentFailure`, `productCatalogFailure`,
  `recommendationCacheFailure`
- **Make something unreachable:** `paymentUnreachable`, `failedReadinessProbe`, `kafkaConsumerDead`
- **Add latency:** `imageSlowLoad`, `intlShippingSlowdown`, `aiSlowResponse`,
  `webInteractionSlowdown`, `productCatalogLockContention`, `kafkaQueueProblems`
- **Exhaust a resource:** `adHighCpu`, `adManualGc`, `emailMemoryLeak`, `valkeyMemoryPressure`,
  `cartMetricCardinalityOverflow`
- **Change traffic:** `loadGeneratorFloodHomepage`
- **Other:** `aiRunawayAgent`, `emitRawPii`

## Fix

Turning a flag off is reversible, which is why it is a tier 2 action — it needs approval but not
the caution a restart or a rollback needs. Always verify afterwards by watching the metric that
alerted return to normal, and note that the service that *alerted* may not be the service whose
metric you should watch: with `paymentUnreachable`, checkout's error rate is the one that falls.
