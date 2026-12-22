import crypto from 'node:crypto';
import mongoose from 'mongoose';

export const TOKEN_PREFIX = 'svl_';

// Only the hash is stored. A database dump therefore cannot be replayed as a
// credential, and there is no way to show an existing token again: it is printed
// once by the creation script and then unrecoverable, like a GitHub PAT.
export const hashToken = (token) => crypto.createHash('sha256').update(token).digest('hex');

export const generateToken = () => `${TOKEN_PREFIX}${crypto.randomBytes(32).toString('base64url')}`;

const serviceTokenSchema = new mongoose.Schema(
  {
    name: { type: String, required: true, trim: true },
    tokenHash: { type: String, required: true, unique: true },
    // The machine acts as this user, so the timeline shows who did what in one place.
    user: { type: mongoose.Schema.Types.ObjectId, ref: 'User', required: true },
    scopes: { type: [String], default: [] },
    lastUsedAt: { type: Date, default: null },
    revokedAt: { type: Date, default: null },
  },
  { timestamps: true, versionKey: false },
);

serviceTokenSchema.set('toJSON', {
  transform: (_doc, ret) => {
    ret.id = ret._id;
    delete ret._id;
    delete ret.tokenHash;
    return ret;
  },
});

export const ServiceToken = mongoose.model('ServiceToken', serviceTokenSchema);
