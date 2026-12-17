import mongoose from 'mongoose';
import { OPEN_STATUSES, POSTMORTEM_REQUIRED, checkTransition, moreSevere } from '@sevline/shared';
import { notFound, ruleViolation, versionConflict } from '../lib/AppError.js';
import { nextSequence } from '../models/Counter.js';
import { Incident } from '../models/Incident.js';
import { TimelineEvent } from '../models/TimelineEvent.js';

const PEOPLE = [
  { path: 'reportedBy', select: 'name role' },
  { path: 'commander', select: 'name role' },
];

async function loadIncident(id) {
  if (!mongoose.isValidObjectId(id)) throw notFound('Incident');
  const incident = await Incident.findById(id);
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
async function casUpdate(incident, expectedVersion, set) {
  const updated = await Incident.findOneAndUpdate(
    { _id: incident._id, version: expectedVersion },
    { $set: set, $inc: { version: 1 } },
    { returnDocument: 'after', runValidators: true },
  ).populate(PEOPLE);

  if (!updated) throw versionConflict();
  return updated;
}

// Note: the incident write and its timeline event are two separate writes.
// See "Known limitations" in the README for why there is no transaction.
const record = (incident, actor, type, fields = {}) =>
  TimelineEvent.create({ incident: incident._id, actor: actor._id, type, ...fields });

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

export async function createIncident(data, user) {
  const incident = await Incident.create({
    ...data,
    peakSeverity: data.severity,
    number: await nextSequence('incident'),
    reportedBy: user._id,
  });
  await record(incident, user, 'created', { to: incident.severity });
  return incident.populate(PEOPLE);
}

export async function updateIncident(id, { version, ...changes }, user) {
  const incident = await loadIncident(id);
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
  const updated = await casUpdate(incident, version, set);

  if (severityChanged) {
    await record(updated, user, 'severity_changed', {
      from: incident.severity,
      to: updated.severity,
    });
  }
  const edited = ['title', 'description', 'services'].filter(
    (f) => f in changes && JSON.stringify(changes[f]) !== JSON.stringify(incident[f]),
  );
  if (edited.length)
    await record(updated, user, 'edited', { body: `Updated ${edited.join(', ')}` });
  return updated;
}

export async function takeCommand(id, { version }, user) {
  const incident = await loadIncident(id);
  assertCurrent(incident, version);
  assertNotClosed(incident);
  if (incident.commander?.equals(user._id)) {
    throw ruleViolation('ALREADY_COMMANDER', 'You are already the incident commander');
  }

  const set = { commander: user._id };
  if (!incident.acknowledgedAt) set.acknowledgedAt = new Date();

  const updated = await casUpdate(incident, version, set);
  await record(updated, user, 'commander_assigned', { to: user.name });
  return updated;
}

export async function transition(id, { to, note, version }, user) {
  const incident = await loadIncident(id);
  assertCurrent(incident, version);
  const check = checkTransition(incident, to);
  if (!check.ok) throw ruleViolation(check.code, check.message);

  const set = { status: to };
  if (to === 'resolved') set.resolvedAt = new Date();
  // Reopening clears resolvedAt, so time-to-resolve measures the final fix,
  // not the first premature "resolved".
  if (incident.status === 'resolved' && to === 'investigating') set.resolvedAt = null;
  if (to === 'closed') set.closedAt = new Date();

  const updated = await casUpdate(incident, version, set);
  await record(updated, user, 'status_changed', {
    from: incident.status,
    to,
    body: note || undefined,
  });
  return updated;
}

export async function addNote(id, { body }, user) {
  const incident = await loadIncident(id);
  assertNotClosed(incident);
  const event = await record(incident, user, 'note', { body });
  return event.populate('actor', 'name role');
}

export async function savePostmortem(id, { version, ...postmortem }, user) {
  const incident = await loadIncident(id);
  assertCurrent(incident, version);
  if (incident.status !== 'resolved') {
    throw ruleViolation(
      'POSTMORTEM_NOT_ALLOWED',
      incident.status === 'closed'
        ? 'Closed incidents are read-only'
        : 'Postmortems can be written once the incident is resolved',
    );
  }

  const updated = await casUpdate(incident, version, {
    postmortem: { ...postmortem, updatedBy: user._id, updatedAt: new Date() },
  });
  await record(updated, user, 'postmortem_updated');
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
