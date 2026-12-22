import { env } from '../config/env.js';
import { WebhookDelivery } from '../models/WebhookDelivery.js';

// Events Firebreak needs to know about. Everything else (notes, edits, severity
// changes) stays inside Sevline: a webhook per timeline row would be noise, and
// the agent can read the incident when it needs the rest.
export const FIREBREAK_EVENTS = [
  'action.approved',
  'action.rejected',
  'incident.status_changed',
  'postmortem_draft.accepted',
];

/**
 * Queue a webhook in the same transaction as the change it describes.
 * No target configured means no rows pile up: a dev machine without Firebreak
 * running should not grow an unbounded outbox.
 */
export async function enqueueWebhook({ event, payload, session }) {
  if (!env.FIREBREAK_WEBHOOK_URL) return null;
  if (!FIREBREAK_EVENTS.includes(event)) return null;

  const [delivery] = await WebhookDelivery.create(
    [{ event, payload, target: env.FIREBREAK_WEBHOOK_URL }],
    // `create` only takes a session when it is given an array of documents.
    session ? { session } : {},
  );
  return delivery;
}
