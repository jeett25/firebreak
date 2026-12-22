import mongoose from 'mongoose';
import { ACTION_STATUSES, ACTION_TIERS } from '@sevline/shared';

const { ObjectId } = mongoose.Schema.Types;

const actionRequestSchema = new mongoose.Schema(
  {
    incident: { type: ObjectId, ref: 'Incident', required: true, index: true },
    actionType: { type: String, required: true },
    params: { type: mongoose.Schema.Types.Mixed, default: {} },
    tier: { type: Number, enum: ACTION_TIERS, required: true },
    rationale: { type: String, required: true },
    // Finding ids the agent cited. The UI turns them into evidence chips.
    evidenceRefs: { type: [String], default: [] },
    blastRadius: { type: String, default: '' },
    undoPlan: { type: String, default: '' },
    dryRun: { type: mongoose.Schema.Types.Mixed, default: {} },
    // Unique, so a retried proposal returns the first request instead of making a second.
    idempotencyKey: { type: String, required: true, unique: true },
    status: { type: String, enum: ACTION_STATUSES, required: true },
    // Own counter for optimistic concurrency, same approach as Incident.
    version: { type: Number, default: 0 },
    requestedBy: { type: ObjectId, ref: 'User', required: true },
    decidedBy: { type: ObjectId, ref: 'User', default: null },
    decidedAt: { type: Date, default: null },
    decisionReason: { type: String, default: '' },
    result: { type: mongoose.Schema.Types.Mixed, default: null },
  },
  { timestamps: true, versionKey: false },
);

actionRequestSchema.index({ incident: 1, createdAt: -1 });
actionRequestSchema.index({ status: 1, createdAt: -1 });

actionRequestSchema.set('toJSON', {
  virtuals: true,
  transform: (_doc, ret) => {
    ret.id = ret._id;
    delete ret._id;
    return ret;
  },
});

export const ActionRequest = mongoose.model('ActionRequest', actionRequestSchema);
