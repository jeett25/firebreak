import mongoose from 'mongoose';
import { AppError } from '../lib/AppError.js';

export const EVENT_TYPES = [
  'created',
  'status_changed',
  'severity_changed',
  'commander_assigned',
  'edited',
  'note',
  'postmortem_updated',
];

const timelineEventSchema = new mongoose.Schema(
  {
    incident: { type: mongoose.Schema.Types.ObjectId, ref: 'Incident', required: true },
    type: { type: String, enum: EVENT_TYPES, required: true },
    actor: { type: mongoose.Schema.Types.ObjectId, ref: 'User', required: true },
    from: String,
    to: String,
    body: String,
  },
  { timestamps: { createdAt: true, updatedAt: false }, versionKey: false },
);

timelineEventSchema.index({ incident: 1, createdAt: 1 });

// The timeline is an audit log: events can be added, never edited or removed.
// Enforced here so no future route can rewrite history by accident.
const refuse = () => {
  throw new AppError(405, 'TIMELINE_IMMUTABLE', 'Timeline events cannot be modified');
};
for (const op of [
  'updateOne',
  'updateMany',
  'findOneAndUpdate',
  'replaceOne',
  'findOneAndReplace',
  'deleteOne',
  'deleteMany',
  'findOneAndDelete',
]) {
  timelineEventSchema.pre(op, refuse);
}
timelineEventSchema.pre('save', function () {
  if (!this.isNew) refuse();
});

timelineEventSchema.set('toJSON', {
  transform: (_doc, ret) => {
    ret.id = ret._id;
    delete ret._id;
    return ret;
  },
});

export const TimelineEvent = mongoose.model('TimelineEvent', timelineEventSchema);
