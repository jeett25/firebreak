---
title: payment runbook
doc_type: runbook
service: payment
updated: 2026-12-24
---

# payment runbook

## What it does

Charges the card. Called only by checkout; it calls nothing. Owned by payments-team. SLO 99.95%
availability, p95 under 1 s.

## Why it rarely alerts even when it is the cause

payment has an alert rule, but the two faults that affect it behave differently:

- **`paymentFailure`** (percentage: 10% through 100%) makes payment return errors. payment's own
  spans carry them, so payment alerts, and so does checkout.
- **`paymentUnreachable`** (on/off) makes payment unreachable. No request arrives, so payment
  emits no error spans and **does not alert**. Only checkout alerts.

So: an alert on checkout with payment silent is the expected signature of `paymentUnreachable`.
Treating payment's silence as evidence of payment's health is the standard mistake here.

## Confirm

Check flag state for both payment flags. Then check whether payment is receiving traffic at all —
a request rate that has dropped to zero while checkout is failing is unreachability, not health.

## Fix

`disable_flag(paymentUnreachable)` or `disable_flag(paymentFailure)`. Tier 2, reversible. Verify
by watching checkout's error rate fall, not payment's, since payment's was never high in the
unreachable case.

## Escalate

Escalate if payment is erroring with no flag set — there is no other injectable cause.
