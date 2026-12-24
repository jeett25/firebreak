import mongoose from 'mongoose';
import { checkActionTransition, initialActionStatus } from '@sevline/shared';
import { notFound, ruleViolation, versionConflict } from '../lib/AppError.js';
import { publishIncidentEvent } from '../lib/incidentEvents.js';
import { withTransaction } from '../lib/transaction.js';
import { ActionRequest } from '../models/ActionRequest.js';
import { loadIncident, record, timelineMessage } from './incidentService.js';
import { enqueueWebhook } from './outbox.js';

const PEOPLE = [
  { path: 'requestedBy', select: 'name role' },
  { path: 'decidedBy', select: 'name role' },
];

export async function getAction(id) {
  if (!mongoose.isValidObjectId(id)) throw notFound('Action');
  const action = await ActionRequest.findById(id).populate(PEOPLE);
  if (!action) throw notFound('Action');
  return action;
}

/**
 * Propose an action. Idempotent on `idempotencyKey`: the agent generates the key from
 * the run and the proposal, so a retry after a network timeout returns the first
 * request instead of asking a human to approve the same fix twice.
 * Tier 2 starts at `proposed` (needs a person); tier 0 and 1 start `auto_approved`.
 */
export async function createAction(incidentId, data, user) {
  const existing = await ActionRequest.findOne({ idempotencyKey: data.idempotencyKey }).populate(
    PEOPLE,
  );
  if (existing) return { action: existing, created: false };

  try {
    return await withTransaction(async ({ session, afterCommit }) => {
      const incident = await loadIncident(incidentId, session);
      if (incident.status === 'closed') {
        throw ruleViolation('INCIDENT_CLOSED', 'Closed incidents are read-only');
      }

      const [action] = await ActionRequest.create(
        [
          {
            ...data,
            incident: incident._id,
            status: initialActionStatus(data.tier),
            requestedBy: user._id,
          },
        ],
        session ? { session } : {},
      );

      const event = await record(
        incident._id,
        user,
        'action_proposed',
        {
          body: `Proposed ${action.actionType}`,
          data: { actionId: String(action._id), actionType: action.actionType, tier: action.tier },
        },
        session,
      );
      // A tier 2 proposal is what a responder has to answer, so the badge says so.
      if (action.status === 'proposed') {
        await mongoose
          .model('Incident')
          .updateOne(
            { _id: incident._id },
            { $set: { aiStatus: 'awaiting_approval' }, $inc: { version: 1 } },
            session ? { session } : {},
          );
      }
      afterCommit(async () => publishIncidentEvent(incident._id, await timelineMessage(event)));
      return { action: await action.populate(PEOPLE), created: true };
    });
  } catch (err) {
    if (err?.code === 11000) {
      const raced = await ActionRequest.findOne({ idempotencyKey: data.idempotencyKey }).populate(
        PEOPLE,
      );
      if (raced) return { action: raced, created: false };
    }
    throw err;
  }
}

/**
 * A responder approves or rejects. Compare-and-set on both the version and the
 * status, so two responders clicking Approve at the same moment cannot both decide:
 * the second filter matches nothing and the caller gets 409. The decision, its
 * timeline event and the webhook that tells Firebreak commit together.
 */
export async function decideAction(id, { decision, reason, version }, user) {
  return withTransaction(async ({ session, afterCommit }) => {
    if (!mongoose.isValidObjectId(id)) throw notFound('Action');
    const action = await ActionRequest.findById(id).session(session);
    if (!action) throw notFound('Action');
    if (action.version !== version) throw versionConflict();

    const to = decision === 'approve' ? 'approved' : 'rejected';
    const check = checkActionTransition(action, to);
    if (!check.ok) throw ruleViolation(check.code, check.message);

    const updated = await ActionRequest.findOneAndUpdate(
      { _id: action._id, version, status: action.status },
      {
        $set: {
          status: to,
          decidedBy: user._id,
          decidedAt: new Date(),
          decisionReason: reason ?? '',
        },
        $inc: { version: 1 },
      },
      { returnDocument: 'after', runValidators: true, session },
    ).populate(PEOPLE);
    if (!updated) throw versionConflict();

    const event = await record(
      updated.incident,
      user,
      to === 'approved' ? 'action_approved' : 'action_rejected',
      {
        body: reason || `${to === 'approved' ? 'Approved' : 'Rejected'} ${updated.actionType}`,
        data: { actionId: String(updated._id), actionType: updated.actionType },
      },
      session,
    );
    await enqueueWebhook({
      event: `action.${to}`,
      payload: {
        actionId: String(updated._id),
        incidentId: String(updated.incident),
        actionType: updated.actionType,
        params: updated.params,
        tier: updated.tier,
        decision: to,
        reason: updated.decisionReason,
        decidedAt: updated.decidedAt,
      },
      session,
    });
    afterCommit(async () => publishIncidentEvent(updated.incident, await timelineMessage(event)));
    return updated;
  });
}

const RESULT_EVENT = {
  // Nobody answered. Its own event type, not a rejection: a rejection is a decision and
  // carries a reason, an expiry is the absence of one, and conflating them would put words
  // in a responder's mouth on the permanent record.
  expired: 'action_expired',
  executing: null, // No timeline noise: the UI already shows "approved".
  executed: 'action_executed',
  verified: 'action_verified',
  verification_failed: 'action_failed',
  undone: 'action_undone',
  failed: 'action_failed',
};

const AI_STATUS_FOR_RESULT = {
  expired: 'escalated',
  executing: 'executing',
  executed: 'executing',
  verified: 'done',
  verification_failed: 'investigating',
  undone: 'escalated',
  failed: 'escalated',
};

const RESULT_BODY = {
  expired: (action) =>
    `No one answered this ${action.actionType} proposal in time, so it expired. Nothing ran.`,
};

/**
 * Remediation reports back what happened. The move is checked against the action
 * state machine, so a late or replayed report cannot drag a verified action back
 * into `executing`.
 */
export async function reportResult(id, { status, details }, user) {
  return withTransaction(async ({ session, afterCommit }) => {
    if (!mongoose.isValidObjectId(id)) throw notFound('Action');
    const action = await ActionRequest.findById(id).session(session);
    if (!action) throw notFound('Action');

    const check = checkActionTransition(action, status);
    if (!check.ok) throw ruleViolation(check.code, check.message);

    const updated = await ActionRequest.findOneAndUpdate(
      { _id: action._id, status: action.status },
      { $set: { status, result: details }, $inc: { version: 1 } },
      { returnDocument: 'after', runValidators: true, session },
    ).populate(PEOPLE);
    if (!updated) throw versionConflict();

    const type = RESULT_EVENT[status];
    const event = type
      ? await record(
          updated.incident,
          user,
          type,
          {
            body:
              RESULT_BODY[status]?.(updated) ??
              `${updated.actionType}: ${status.replace('_', ' ')}`,
            data: { actionId: String(updated._id), actionType: updated.actionType, details },
          },
          session,
        )
      : null;

    await mongoose
      .model('Incident')
      .updateOne(
        { _id: updated.incident },
        { $set: { aiStatus: AI_STATUS_FOR_RESULT[status] }, $inc: { version: 1 } },
        session ? { session } : {},
      );

    if (event) {
      afterCommit(async () => publishIncidentEvent(updated.incident, await timelineMessage(event)));
    }
    return updated;
  });
}

export const listActionsForIncident = (incidentId) =>
  ActionRequest.find({ incident: incidentId }).sort({ createdAt: -1 }).populate(PEOPLE);
