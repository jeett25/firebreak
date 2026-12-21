import jwt from 'jsonwebtoken';
import { env } from '../config/env.js';
import { AppError } from '../lib/AppError.js';
import { User } from '../models/User.js';

export const AUTH_COOKIE = 'sevline_token';

export async function requireAuth(req, _res, next) {
  const token = req.cookies?.[AUTH_COOKIE];
  if (!token) throw new AppError(401, 'UNAUTHENTICATED', 'Please sign in');

  let payload;
  try {
    // Pin the algorithm so a future key change can't open alg-confusion attacks.
    payload = jwt.verify(token, env.JWT_SECRET, { algorithms: ['HS256'] });
  } catch {
    throw new AppError(401, 'UNAUTHENTICATED', 'Your session has expired. Please sign in again');
  }

  // Load the user on every request so a deleted account or changed role takes
  // effect immediately rather than when the token expires.
  const user = await User.findById(payload.sub);
  if (!user) throw new AppError(401, 'UNAUTHENTICATED', 'Please sign in');

  req.user = user;
  next();
}

export const requireRole = (role) => (req, _res, next) => {
  if (req.user.role !== role) {
    throw new AppError(403, 'FORBIDDEN', `Only ${role}s can do this`);
  }
  next();
};
