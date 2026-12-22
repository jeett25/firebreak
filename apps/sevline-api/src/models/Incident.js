import mongoose from 'mongoose';
import {
  AI_STATUSES,
  INCIDENT_SOURCES,
  OPEN_STATUSES,
  SEVERITIES,
  STATUSES,
} from '@sevline/shared';

const { ObjectId } = mongoose.Schema.Types;

const actionItemSchema = new mongoose.Schema({
  title: { type: String, required: true },
  owner: { type: String, default: '' },
  done: { type: Boolean, default: false },
});

const postmortemSchema = new mongoose.Schema(
  {
    summary: { type: String, default: '' },
    rootCause: { type: String, default: '' },
    impact: { type: String, default: '' },
    actionItems: { type: [actionItemSchema], default: [] },
    updatedBy: { type: ObjectId, ref: 'User' },
    updatedAt: Date,
  },
  { _id: false },
);

const draftSchema = new mongoose.Schema(
  {
    summary: { type: String, default: '' },
    rootCause: { type: String, default: '' },
    impact: { type: String, default: '' },
    actionItems: { type: [actionItemSchema], default: [] },
    generatedBy: { type: String, default: 'firebreak' },
    generatedAt: Date,
    // Who put this draft in front of themselves to edit. Accepting is an audit fact,
    // not a postmortem: `postmortem` stays empty until a human saves it.
    acceptedBy: { type: ObjectId, ref: 'User', default: null },
    acceptedAt: { type: Date, default: null },
  },
  { _id: false },
);

const incidentSchema = new mongoose.Schema(
  {
    number: { type: Number, required: true, unique: true },
    title: { type: String, required: true, trim: true },
    description: { type: String, default: '' },
    severity: { type: String, enum: SEVERITIES, required: true },
    // Worst severity the incident has had; decides whether a postmortem is required.
    peakSeverity: { type: String, enum: SEVERITIES, required: true },
    status: { type: String, enum: STATUSES, default: 'investigating' },
    services: { type: [String], default: [] },
    reportedBy: { type: ObjectId, ref: 'User', required: true },
    commander: { type: ObjectId, ref: 'User', default: null },
    acknowledgedAt: { type: Date, default: null },
    resolvedAt: { type: Date, default: null },
    closedAt: { type: Date, default: null },
    postmortem: { type: postmortemSchema, default: null },
    // Firebreak's draft. Separate from `postmortem` on purpose: a draft must never
    // satisfy the SEV1/SEV2 close rule, which only a human-written postmortem can.
    postmortemDraft: { type: draftSchema, default: null },
    source: { type: String, enum: INCIDENT_SOURCES, default: 'human' },
    // Alertmanager's fingerprint for the alert that opened this incident.
    alertFingerprint: { type: String, default: null },
    aiStatus: { type: String, enum: AI_STATUSES, default: 'idle' },
    // Our own version counter for optimistic concurrency (see incidentService.casUpdate).
    version: { type: Number, default: 0 },
  },
  { timestamps: true, versionKey: false },
);

incidentSchema.index({ status: 1, severity: 1, createdAt: -1 });
incidentSchema.index({ createdAt: -1 });
// One open incident per alert fingerprint. The uniqueness is enforced by the database,
// so two alert copies racing in parallel cannot both create an incident: the loser gets
// a duplicate-key error and the service returns the existing incident instead.
incidentSchema.index(
  { alertFingerprint: 1 },
  {
    unique: true,
    partialFilterExpression: {
      alertFingerprint: { $type: 'string' },
      status: { $in: OPEN_STATUSES },
    },
  },
);

incidentSchema.virtual('key').get(function () {
  return `INC-${this.number}`;
});

incidentSchema.set('toJSON', {
  virtuals: true,
  transform: (_doc, ret) => {
    delete ret._id;
    return ret;
  },
});

export const Incident = mongoose.model('Incident', incidentSchema);
