import mongoose from 'mongoose';
import { SEVERITIES, STATUSES } from '@sevline/shared';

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
    // Our own version counter for optimistic concurrency (see incidentService.casUpdate).
    version: { type: Number, default: 0 },
  },
  { timestamps: true, versionKey: false },
);

incidentSchema.index({ status: 1, severity: 1, createdAt: -1 });
incidentSchema.index({ createdAt: -1 });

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
