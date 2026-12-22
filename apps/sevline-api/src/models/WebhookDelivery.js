import mongoose from 'mongoose';

export const DELIVERY_STATUSES = ['pending', 'delivering', 'delivered', 'failed'];

// The transactional outbox. A row is written in the same transaction as the change
// it describes, so "the decision was recorded but Firebreak was never told" cannot
// happen: either both are committed or neither is.
const webhookDeliverySchema = new mongoose.Schema(
  {
    event: { type: String, required: true },
    payload: { type: mongoose.Schema.Types.Mixed, required: true },
    target: { type: String, required: true },
    status: { type: String, enum: DELIVERY_STATUSES, default: 'pending', index: true },
    attempts: { type: Number, default: 0 },
    nextAttemptAt: { type: Date, default: () => new Date() },
    deliveredAt: { type: Date, default: null },
    lastError: { type: String, default: '' },
  },
  { timestamps: true, versionKey: false },
);

// The worker's claim query: oldest due row first.
webhookDeliverySchema.index({ status: 1, nextAttemptAt: 1 });

webhookDeliverySchema.set('toJSON', {
  transform: (_doc, ret) => {
    ret.id = ret._id;
    delete ret._id;
    return ret;
  },
});

export const WebhookDelivery = mongoose.model('WebhookDelivery', webhookDeliverySchema);
