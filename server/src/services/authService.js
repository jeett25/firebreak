import bcrypt from 'bcryptjs';
import jwt from 'jsonwebtoken';
import { env, isTest } from '../config/env.js';
import { AppError } from '../lib/AppError.js';
import { User } from '../models/User.js';

// 12 rounds in real use; fewer in tests, where hashing speed is all that matters.
const BCRYPT_ROUNDS = isTest ? 4 : 12;
export const SESSION_HOURS = 8;

// Compared against when the email doesn't exist, so a login attempt takes the
// same time whether or not the account is real (no user enumeration by timing).
const DUMMY_HASH = bcrypt.hashSync('not-a-real-password', BCRYPT_ROUNDS);

export const hashPassword = (password) => bcrypt.hash(password, BCRYPT_ROUNDS);

export async function register({ name, email, password }) {
  if (await User.exists({ email })) {
    throw new AppError(409, 'EMAIL_TAKEN', 'An account with this email already exists');
  }
  // Self-registration always creates a reporter; responder access is granted, not claimed.
  return User.create({ name, email, passwordHash: await hashPassword(password), role: 'reporter' });
}

export async function login({ email, password }) {
  const user = await User.findOne({ email }).select('+passwordHash');
  const valid = await bcrypt.compare(password, user?.passwordHash ?? DUMMY_HASH);
  if (!user || !valid) {
    throw new AppError(401, 'INVALID_CREDENTIALS', 'Invalid email or password');
  }
  return user;
}

export const signToken = (user) =>
  jwt.sign({ sub: user.id }, env.JWT_SECRET, {
    algorithm: 'HS256',
    expiresIn: `${SESSION_HOURS}h`,
  });
