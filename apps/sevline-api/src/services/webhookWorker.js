import crypto from 'node:crypto';
import { env, webhooksEnabled } from '../config/env.js';
import { logger } from '../lib/logger.js';
import { WebhookDelivery } from '../models/WebhookDelivery.js';

const MAX_ATTEMPTS = 8;
const REQUEST_TIMEOUT_MS = 5000;
// A row stuck in `delivering` means the process died mid-send; after this it is
// retried rather than left orphaned.
const CLAIM_TIMEOUT_MS = 60_000;

/**
 * Sign the body the way PROJECT.md §7.4 specifies:
 *   X-Sevline-Signature: sha256=HMAC(secret, timestamp + "." + body)
 * The timestamp is inside the signed string, so a captured delivery cannot be
 * replayed later with a fresh timestamp: changing it invalidates the signature,
 * and Firebreak rejects anything outside its time window.
 */
export function signPayload({ timestamp, body, secret }) {
  const mac = crypto.createHmac('sha256', secret).update(`${timestamp}.${body}`).digest('hex');
  return `sha256=${mac}`;
}

// Exponential backoff with full jitter. Without the jitter, a target that comes back
// up is hit by every pending delivery in the same instant (a thundering herd).
export function nextDelayMs(attempts) {
  const base = Math.min(2 ** attempts * 1000, 5 * 60 * 1000);
  return Math.round(base / 2 + Math.random() * (base / 2));
}

/**
 * Take one due delivery. `findOneAndUpdate` is the claim: the status flips to
 * `delivering` in the same atomic operation that reads the row, so two workers (or
 * two API replicas) can never pick up the same delivery.
 */
async function claimNext() {
  const now = new Date();
  return WebhookDelivery.findOneAndUpdate(
    {
      $or: [
        { status: 'pending', nextAttemptAt: { $lte: now } },
        { status: 'delivering', updatedAt: { $lte: new Date(now - CLAIM_TIMEOUT_MS) } },
      ],
    },
    { $set: { status: 'delivering' }, $inc: { attempts: 1 } },
    { returnDocument: 'after', sort: { nextAttemptAt: 1 } },
  );
}

async function deliver(delivery) {
  const body = JSON.stringify(delivery.payload);
  const timestamp = Math.floor(Date.now() / 1000).toString();

  const response = await fetch(delivery.target, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Sevline-Event': delivery.event,
      // Firebreak dedupes on this id, so a retry of a delivery that actually
      // arrived is ignored rather than acted on twice.
      'X-Sevline-Delivery': String(delivery._id),
      'X-Sevline-Timestamp': timestamp,
      'X-Sevline-Signature': signPayload({ timestamp, body, secret: env.WEBHOOK_SECRET }),
    },
    body,
    signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
  });

  if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
}

export async function processDueDeliveries() {
  let handled = 0;
  for (let delivery = await claimNext(); delivery; delivery = await claimNext()) {
    try {
      await deliver(delivery);
      await WebhookDelivery.updateOne(
        { _id: delivery._id },
        { $set: { status: 'delivered', deliveredAt: new Date(), lastError: '' } },
      );
      logger.info({ event: delivery.event, delivery: String(delivery._id) }, 'webhook delivered');
    } catch (err) {
      const giveUp = delivery.attempts >= MAX_ATTEMPTS;
      await WebhookDelivery.updateOne(
        { _id: delivery._id },
        {
          $set: {
            status: giveUp ? 'failed' : 'pending',
            lastError: String(err?.message ?? err).slice(0, 500),
            nextAttemptAt: new Date(Date.now() + nextDelayMs(delivery.attempts)),
          },
        },
      );
      logger[giveUp ? 'error' : 'warn'](
        { event: delivery.event, attempts: delivery.attempts, err: String(err?.message ?? err) },
        giveUp ? 'webhook gave up' : 'webhook delivery failed, will retry',
      );
    }
    handled += 1;
    // One pass does not drain an unbounded backlog, so a flood cannot starve the tick.
    if (handled >= 20) break;
  }
  return handled;
}

/**
 * Polls the outbox. Polling, not a queue: the deliveries are low-volume and the
 * outbox has to be read from the database anyway for the crash-safety it exists for.
 */
export function startWebhookWorker() {
  if (!webhooksEnabled) {
    logger.info('Webhook delivery is off (no FIREBREAK_WEBHOOK_URL or WEBHOOK_SECRET)');
    return () => {};
  }

  let running = false;
  const tick = async () => {
    if (running) return; // Never two passes at once in this process.
    running = true;
    try {
      await processDueDeliveries();
    } catch (err) {
      logger.error({ err }, 'webhook worker tick failed');
    } finally {
      running = false;
    }
  };

  const timer = setInterval(tick, env.WEBHOOK_POLL_MS);
  timer.unref();
  logger.info(
    `Webhook worker polling every ${env.WEBHOOK_POLL_MS}ms → ${env.FIREBREAK_WEBHOOK_URL}`,
  );
  return () => clearInterval(timer);
}
