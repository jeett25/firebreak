import mongoose from 'mongoose';
import { ROLES } from '@sevline/shared';

const userSchema = new mongoose.Schema(
  {
    name: { type: String, required: true, trim: true },
    email: { type: String, required: true, unique: true, lowercase: true, trim: true },
    passwordHash: { type: String, required: true, select: false },
    role: { type: String, enum: ROLES, default: 'reporter' },
  },
  { timestamps: true },
);

userSchema.set('toJSON', {
  transform: (_doc, ret) => ({ id: ret._id, name: ret.name, email: ret.email, role: ret.role }),
});

export const User = mongoose.model('User', userSchema);
