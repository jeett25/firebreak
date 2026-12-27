import mongoose from 'mongoose';
import { OPEN_STATUSES, POSTMORTEM_REQUIRED, checkTransition, moreSevere } from '@sevline/shared';
import { notFound, ruleViolation, versionConflict } from '../lib/AppError.js';
import { publishIncidentEvent } from '../lib/incidentEvents.js';
import { withTransaction } from '../lib/transaction.js';
import { nextSequence } from '../models/Counter.js';
import { Incident } from '../models/Incident.js';
import { TimelineEvent } from '../models/TimelineEvent.js';
import { enqueueWebhook } from './outbox.js';

const PEOPLE = [
  { path: 'reportedBy', select: 'name role' },
  { path: 'commander', select: 'name role' },
];

export async function loadIncident(id, session = null) {
  if (!mongoose.isValidObjectId(id)) throw notFound('Incident');
  const incident = await Incident.findById(id).session(session);
  if (!incident) throw notFound('Incident');
  return incident;
}

// Runs before any rule check. If the client's view is stale, the honest answer
// is "someone else changed this" (409), not whichever rule the newer state
// happens to break (422).
function assertCurrent(incident, version) {
  if (incident.version !== version) throw versionConflict();
}

function assertNotClosed(incident) {
  if (incident.status === 'closed') {
    throw ruleViolation('INCIDENT_CLOSED', 'Closed incidents are read-only');
  }
}

/**
 * Compare-and-set write. The filter includes the version the caller validated
 * against, so if anyone changed the incident between our read and this write,
 * the filter matches nothing and we return 409 instead of silently
 * overwriting their change. Callers check assertCurrent first.
 */
async function casUpdate(incident, expectedVersion, set, session) {
  const updated = await Incident.findOneAndUpdate(
    { _id: incident._id, version: expectedVersion },
    { $set: set, $inc: { version: 1 } },
    { returnDocument: 'after', runValidators: true, session },
  ).populate(PEOPLE);

  if (!updated) throw versionConflict();
  return updated;
}

/**
 * Append one timeline event. The incident change, this event and any webhook row
 * are written with the same session, so the audit trail can never be missing the
 * event for a change that happened (§7.4).
 */
export async function record(incidentId, actor, type, fields = {}, session = null) {
  const [event] = await TimelineEvent.create(
    [{ incident: incidentId, actor: actor._id, type, ...fields }],
    session ? { session } : {},
  );
  return event;
}

// Pushed to SSE subscribers after the transaction commits.
export const timelineMessage = async (event) => ({
  type: 'timeline',
  id: String(event._id),
  event: (await event.populate('actor', 'name role')).toJSON(),
});

export const incidentMessage = (incident) => ({
  type: 'incident',
  id: `incident-${incident._id}-${incident.version}`,
  incident: incident.toJSON(),
});

const escapeRegex = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

export async function listIncidents({ status, severity, q, page, limit }) {
  const filter = {};
  if (status === 'open') filter.status = { $in: OPEN_STATUSES };
  else if (status) filter.status = status;
  if (severity) filter.severity = severity;
  if (q) {
    const number = q.match(/^(?:inc-)?(\d+)$/i)?.[1];
    filter.$or = [{ title: { $regex: escapeRegex(q), $options: 'i' } }];
    if (number) filter.$or.push({ number: Number(number) });
  }

  const [items, total] = await Promise.all([
    Incident.find(filter)
      .sort({ createdAt: -1 })
      .skip((page - 1) * limit)
      .limit(limit)
      .populate(PEOPLE),
    Incident.countDocuments(filter),
  ]);
  return { items, total, page, pages: Math.max(1, Math.ceil(total / limit)) };
}

export async function getIncident(id) {
  const incident = await loadIncident(id);
  const [populated, timeline] = await Promise.all([
    incident.populate(PEOPLE),
    TimelineEvent.find({ incident: incident._id })
      .sort({ createdAt: 1, _id: 1 })
      .populate('actor', 'name role'),
  ]);
  return { incident: populated, timeline };
}

const openWithFingerprint = (fingerprint) =>
  Incident.findOne({ alertFingerprint: fingerprint, status: { $in: OPEN_STATUSES } }).populate(
    PEOPLE,
  );

/**
 * Create an incident. With an `alertFingerprint` the create is idempotent: the same
 * alert arriving again returns the open incident instead of opening a second one.
 * Two checks, because one is not enough: a lookup first (the common case, no error
 * in the log), and the unique partial index as the real guarantee for two copies
 * that race. `created` tells the controller whether to answer 201 or 200.
 */
export async function createIncident(data, user) {
  const { alertFingerprint } = data;
  if (alertFingerprint) {
    const existing = await openWithFingerprint(alertFingerprint);
    if (existing) return { incident: existing, created: false };
  }

  try {
    return await withTransaction(async ({ session, afterCommit }) => {
      const [incident] = await Incident.create(
        [
          {
            ...data,
            peakSeverity: data.severity,
            number: await nextSequence('incident', session),
            reportedBy: user._id,
            // An alert-born incident starts with its run about to begin.
            aiStatus: data.source === 'firebreak' ? 'investigating' : 'idle',
          },
        ],
        session ? { session } : {},
      );
      const event = await record(incident._id, user, 'created', { to: incident.severity }, session);
      afterCommit(async () => publishIncidentEvent(incident._id, await timelineMessage(event)));
      return { incident: await incident.populate(PEOPLE), created: true };
    });
  } catch (err) {
    // The index fired: another copy of the same alert won the race.
    if (err?.code === 11000 && alertFingerprint) {
      const existing = await openWithFingerprint(alertFingerprint);
      if (existing) return { incident: existing, created: false };
    }
    throw err;
  }
}

export async function updateIncident(id, { version, ...changes }, user) {
  return withTransaction(async ({ session, afterCommit }) => {
    const incident = await loadIncident(id, session);
    assertCurrent(incident, version);
    assertNotClosed(incident);

    const severityChanged = changes.severity && changes.severity !== incident.severity;
    // Severity is part of the record once resolved; the postmortem decision is
    // made from peakSeverity, which only ever moves towards more severe.
    if (severityChanged && incident.status === 'resolved') {
      throw ruleViolation('SEVERITY_LOCKED', 'Severity cannot change once an incident is resolved');
    }

    const set = { ...changes };
    if (severityChanged) {
      set.peakSeverity = moreSevere(incident.peakSeverity ?? incident.severity, changes.severity);
    }
    const updated = await casUpdate(incident, version, set, session);

    const events = [];
    if (severityChanged) {
      events.push(
        await record(
          updated._id,
          user,
          'severity_changed',
          { from: incident.severity, to: updated.severity },
          session,
        ),
      );
    }
    const edited = ['title', 'description', 'services'].filter(
      (f) => f in changes && JSON.stringify(changes[f]) !== JSON.stringify(incident[f]),
    );
    if (edited.length) {
      events.push(
        await record(
          updated._id,
          user,
          'edited',
          { body: `Updated ${edited.join(', ')}` },
          session,
        ),
      );
    }
    afterCommit(async () => {
      for (const event of events) publishIncidentEvent(updated._id, await timelineMessage(event));
      publishIncidentEvent(updated._id, incidentMessage(updated));
    });
    return updated;
  });
}

export async function takeCommand(id, { version }, user) {
  return withTransaction(async ({ session, afterCommit }) => {
    const incident = await loadIncident(id, session);
    assertCurrent(incident, version);
    assertNotClosed(incident);
    if (incident.commander?.equals(user._id)) {
      throw ruleViolation('ALREADY_COMMANDER', 'You are already the incident commander');
    }

    const set = { commander: user._id };
    if (!incident.acknowledgedAt) set.acknowledgedAt = new Date();

    const updated = await casUpdate(incident, version, set, session);
    const event = await record(updated._id, user, 'commander_assigned', { to: user.name }, session);
    afterCommit(async () => {
      publishIncidentEvent(updated._id, await timelineMessage(event));
      publishIncidentEvent(updated._id, incidentMessage(updated));
    });
    return updated;
  });
}

export async function transition(id, { to, note, version }, user) {
  return withTransaction(async ({ session, afterCommit }) => {
    const incident = await loadIncident(id, session);
    assertCurrent(incident, version);
    const check = checkTransition(incident, to);
    if (!check.ok) throw ruleViolation(check.code, check.message);

    const set = { status: to };
    if (to === 'resolved') set.resolvedAt = new Date();
    // Reopening clears resolvedAt, so time-to-resolve measures the final fix,
    // not the first premature "resolved".
    if (incident.status === 'resolved' && to === 'investigating') set.resolvedAt = null;
    if (to === 'closed') set.closedAt = new Date();

    const updated = await casUpdate(incident, version, set, session);
    const event = await record(
      updated._id,
      user,
      'status_changed',
      { from: incident.status, to, body: note || undefined },
      session,
    );
    // Firebreak stops investigating an incident a human has resolved or closed.
    await enqueueWebhook({
      event: 'incident.status_changed',
      payload: {
        incidentId: String(updated._id),
        key: updated.key,
        from: incident.status,
        to,
        aiStatus: updated.aiStatus,
      },
      session,
    });
    afterCommit(async () => {
      publishIncidentEvent(updated._id, await timelineMessage(event));
      publishIncidentEvent(updated._id, incidentMessage(updated));
    });
    return updated;
  });
}

export async function addNote(id, { body }, user) {
  return withTransaction(async ({ session, afterCommit }) => {
    const incident = await loadIncident(id, session);
    assertNotClosed(incident);
    const event = await record(incident._id, user, 'note', { body }, session);
    afterCommit(async () => publishIncidentEvent(incident._id, await timelineMessage(event)));
    return event.populate('actor', 'name role');
  });
}

export async function savePostmortem(id, { version, ...postmortem }, user) {
  return withTransaction(async ({ session, afterCommit }) => {
    const incident = await loadIncident(id, session);
    assertCurrent(incident, version);
    if (incident.status !== 'resolved') {
      throw ruleViolation(
        'POSTMORTEM_NOT_ALLOWED',
        incident.status === 'closed'
          ? 'Closed incidents are read-only'
          : 'Postmortems can be written once the incident is resolved',
      );
    }

    const updated = await casUpdate(
      incident,
      version,
      { postmortem: { ...postmortem, updatedBy: user._id, updatedAt: new Date() } },
      session,
    );
    const event = await record(updated._id, user, 'postmortem_updated', {}, session);
    afterCommit(async () => {
      publishIncidentEvent(updated._id, await timelineMessage(event));
      publishIncidentEvent(updated._id, incidentMessage(updated));
    });
    return updated;
  });
}

/**
 * Firebreak's draft. It is stored outside `postmortem` and carries no `version`,
 * because a draft never competes with a human edit: the human copy is only touched
 * when a responder accepts the draft, and only through the normal postmortem route.
 *
 * Two things the first version of this got wrong, both fixed in Session 9: it replaced
 * the whole `postmortemDraft` subdocument, which cleared the acceptance a responder had
 * recorded on it, and it allowed a rewrite of a draft that had already been accepted.
 */
export async function savePostmortemDraft(id, draft, user) {
  return withTransaction(async ({ session, afterCommit }) => {
    const incident = await loadIncident(id, session);
    assertNotClosed(incident);

    // An accepted draft belongs to the responder who accepted it. Overwriting the text
    // they put their name against is refused here rather than left to the client: the
    // agent's own writer checks too, but any other client with the capability would
    // otherwise replace it silently.
    if (incident.postmortemDraft?.acceptedAt) {
      throw ruleViolation(
        'DRAFT_ALREADY_ACCEPTED',
        'This draft has been accepted by a responder and cannot be replaced',
      );
    }

    // Not a CAS: this field has one writer.
    //
    // Two shapes, and the difference matters. When a draft already exists the content fields
    // are set one by one, so the write cannot clear the `acceptedBy`/`acceptedAt` recorded on
    // it — which is exactly what `$set: { postmortemDraft: ... }` used to do. When there is
    // none, the whole subdocument is written: Mongo refuses a dotted path into an explicit
    // `null` ("Cannot create field 'actionItems' in element {postmortemDraft: null}", a real
    // 500 on the first draft this service ever wrote), and there is nothing to preserve.
    const set = incident.postmortemDraft
      ? {
          'postmortemDraft.summary': draft.summary,
          'postmortemDraft.rootCause': draft.rootCause,
          'postmortemDraft.impact': draft.impact,
          'postmortemDraft.actionItems': draft.actionItems,
          'postmortemDraft.generatedBy': draft.generatedBy,
          'postmortemDraft.generatedAt': new Date(),
        }
      : { postmortemDraft: { ...draft, generatedAt: new Date() } };

    const updated = await Incident.findOneAndUpdate(
      { _id: incident._id },
      { $set: { ...set, aiStatus: 'done' }, $inc: { version: 1 } },
      { returnDocument: 'after', runValidators: true, session },
    ).populate(PEOPLE);

    const event = await record(
      updated._id,
      user,
      'postmortem_drafted',
      { body: draft.summary?.slice(0, 500) ?? '' },
      session,
    );
    afterCommit(async () => {
      publishIncidentEvent(updated._id, await timelineMessage(event));
      publishIncidentEvent(updated._id, incidentMessage(updated));
    });
    return updated;
  });
}

/**
 * Accepting a draft copies it into the editable postmortem form. The human still has
 * to save it, so the close rule is satisfied by a person, never by the agent (§18).
 */
export async function acceptPostmortemDraft(id, { version }, user) {
  return withTransaction(async ({ session, afterCommit }) => {
    const incident = await loadIncident(id, session);
    assertCurrent(incident, version);
    if (!incident.postmortemDraft) {
      throw ruleViolation('NO_DRAFT', 'There is no draft to accept');
    }
    if (incident.status !== 'resolved') {
      throw ruleViolation(
        'POSTMORTEM_NOT_ALLOWED',
        incident.status === 'closed'
          ? 'Closed incidents are read-only'
          : 'Postmortems can be written once the incident is resolved',
      );
    }

    if (incident.postmortemDraft.acceptedAt) {
      throw ruleViolation('DRAFT_ALREADY_ACCEPTED', 'This draft has already been accepted');
    }

    const updated = await casUpdate(
      incident,
      version,
      { 'postmortemDraft.acceptedBy': user._id, 'postmortemDraft.acceptedAt': new Date() },
      session,
    );
    const event = await record(
      updated._id,
      user,
      'postmortem_draft_accepted',
      { body: 'Accepted the Firebreak draft for editing' },
      session,
    );
    await enqueueWebhook({
      event: 'postmortem_draft.accepted',
      payload: { incidentId: String(updated._id), key: updated.key },
      session,
    });
    afterCommit(async () => {
      publishIncidentEvent(updated._id, await timelineMessage(event));
      publishIncidentEvent(updated._id, incidentMessage(updated));
    });
    return updated;
  });
}

/**
 * A finding is one thing an agent learned. `findingId` is the agent's own id, so a
 * retried tool call writes nothing new: the same id is ignored rather than duplicated.
 */
export async function addFinding(id, finding, user) {
  return withTransaction(async ({ session, afterCommit }) => {
    const incident = await loadIncident(id, session);
    assertNotClosed(incident);

    const duplicate = await TimelineEvent.findOne({
      incident: incident._id,
      type: 'agent_finding',
      'data.findingId': finding.findingId,
    }).session(session);
    if (duplicate) return { event: await duplicate.populate('actor', 'name role'), created: false };

    const event = await record(
      incident._id,
      user,
      'agent_finding',
      { body: finding.title, data: finding },
      session,
    );
    afterCommit(async () => publishIncidentEvent(incident._id, await timelineMessage(event)));
    return { event: await event.populate('actor', 'name role'), created: true };
  });
}

// Firebreak reports where its run is. It is display state only: it can never move
// the incident status, which is the human's (§7.1).
export async function setAiStatus(id, aiStatus) {
  const updated = await Incident.findOneAndUpdate(
    { _id: id },
    { $set: { aiStatus }, $inc: { version: 1 } },
    { returnDocument: 'after', runValidators: true },
  ).populate(PEOPLE);
  if (!updated) throw notFound('Incident');
  publishIncidentEvent(updated._id, incidentMessage(updated));
  return updated;
}

export async function getStats({ days = 30 } = {}) {
  const since = new Date(Date.now() - days * 24 * 60 * 60 * 1000);
  const avgMs = (end) => ({
    $avg: { $cond: [{ $ne: [`$${end}`, null] }, { $subtract: [`$${end}`, '$createdAt'] }, null] },
  });

  const [result] = await Incident.aggregate([
    {
      $facet: {
        openBySeverity: [
          { $match: { status: { $in: OPEN_STATUSES } } },
          { $group: { _id: '$severity', count: { $sum: 1 } } },
        ],
        awaitingPostmortem: [
          {
            $match: {
              status: 'resolved',
              peakSeverity: { $in: POSTMORTEM_REQUIRED },
              // Text is trimmed by validation, so "complete" means both fields non-empty.
              $or: [
                { postmortem: null },
                { 'postmortem.summary': { $in: ['', null] } },
                { 'postmortem.rootCause': { $in: ['', null] } },
              ],
            },
          },
          { $count: 'count' },
        ],
        recent: [
          { $match: { createdAt: { $gte: since } } },
          {
            $group: {
              _id: null,
              total: { $sum: 1 },
              mttaMs: avgMs('acknowledgedAt'),
              mttrMs: avgMs('resolvedAt'),
            },
          },
        ],
      },
    },
  ]);

  const recent = result.recent[0] ?? { total: 0, mttaMs: null, mttrMs: null };
  return {
    windowDays: days,
    openBySeverity: Object.fromEntries(result.openBySeverity.map((r) => [r._id, r.count])),
    awaitingPostmortem: result.awaitingPostmortem[0]?.count ?? 0,
    incidentsInWindow: recent.total,
    mttaMs: recent.mttaMs,
    mttrMs: recent.mttrMs,
  };
}
