---
title: Order events are backing up
doc_type: runbook
service: general
updated: 2026-12-24
---

# Order events are backing up

## Symptom

Consumer lag on the Kafka order topic grows and does not recover. **Nothing alerts on this.** The
alert rules watch error rate and latency on HTTP-facing services only, and queue lag is neither,
so this condition is found by looking rather than by being told. That is itself worth remembering:
the absence of an alert is not evidence that the queue is healthy.

## Why it does not fail user requests

Checkout writes the order event and returns. Nothing in the user's request path waits for a
consumer. So a complete consumer outage looks, from the shop's point of view, entirely healthy:
orders are accepted, the error rate is flat, p95 is flat. What suffers is everything downstream of
the queue — fraud checks, accounting, anything reading the topic. The damage is invisible until
someone asks why yesterday's orders have not been reconciled.

## Confirm it

Check whether consumers are reading at all, and whether the lag is growing or merely large. A
large but flat lag is a backlog draining; a growing lag is an outage. Look at the consumer spans
in traces: if the producer spans are present and the consumer spans stop, the consumer is dead
rather than slow.

## Likely causes

1. **`kafkaConsumerDead`** — the consumer stops reading entirely. Lag grows linearly and forever.
2. **`kafkaQueueProblems`** — adds a delay (1 s, 3 s, 5 s) to queue operations. The consumer keeps
   up at low volume and falls behind as volume rises, so lag grows in steps rather than smoothly.
3. **A genuine throughput mismatch** — producers outpacing consumers with no fault injected.

## Fix

Turn the flag off, then let the backlog drain before concluding anything; lag falling steadily is
success even while it is still large. If the consumer is dead rather than slow, it needs
restarting after the flag is cleared.

## Escalate

Escalate if lag grows with no flag set. Nothing in the lab's injectable set causes that, and
reconciliation of a real backlog is not a remediation action.
