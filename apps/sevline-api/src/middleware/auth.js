import jwt from 'jsonwebtoken';
import { can, deniedMessage } from '@sevline/shared';
import { env } from '../config/env.js';
import { AppError } from '../lib/AppError.js';
import { ServiceToken, hashToken } from '../models/ServiceToken.js';
import { User } from '../models/User.js';

export const AUTH_COOKIE = 'sevline_token';

const unauthenticated = (message = 'Please sign in') =>
  new AppError(401, 'UNAUTHENTICATED', message);

async function userFromCookie(token) {
  let payload;
  try {
    // Pin the algorithm so a future key change can't open alg-confusion attacks.
    payload = jwt.verify(token, env.JWT_SECRET, { algorithms: ['HS256'] });
  } catch {
    throw unauthenticated('Your session has expired. Please sign in again');
  }
  // Load the user on every request so a deleted account or changed role takes
  // effect immediately rather than when the token expires.
  const user = await User.findById(payload.sub);
  if (!user) throw unauthenticated();
  return { user, serviceToken: null };
}

async function userFromBearer(token) {
  // The lookup is by hash, so the plaintext token never touches the database or a log.
  const serviceToken = await ServiceToken.findOne({
    tokenHash: hashToken(token),
    revokedAt: null,
  }).populate('user');
  if (!serviceToken?.user) throw unauthenticated('Invalid service token');

  // Fire-and-forget: a token's last use is useful for auditing but not worth
  // adding a write to the critical path of every agent request.
  ServiceToken.updateOne({ _id: serviceToken._id }, { $set: { lastUsedAt: new Date() } }).catch(
    () => {},
  );
  return { user: serviceToken.user, serviceToken };
}

const bearerOf = (req) => {
  const header = req.get('authorization') ?? '';
  const [scheme, value] = header.split(' ');
  return scheme?.toLowerCase() === 'bearer' && value ? value.trim() : null;
};

/**
 * Accepts either a browser session cookie or a machine bearer token. A request may
 * carry both (a signed-in developer running curl); the bearer wins, because the
 * explicit credential is the one the caller meant to use.
 */
export async function requireAuth(req, _res, next) {
  const bearer = bearerOf(req);
  const cookie = req.cookies?.[AUTH_COOKIE];
  if (!bearer && !cookie) throw unauthenticated();

  const { user, serviceToken } = bearer
    ? await userFromBearer(bearer)
    : await userFromCookie(cookie);

  req.user = user;
  req.serviceToken = serviceToken;
  next();
}

/**
 * The single permission check. Routes name what they do, not who may do it, so the
 * answer always comes from the capability table in `@sevline/shared`.
 */
export const requireCapability = (capability) => (req, _res, next) => {
  if (!can(req.user.role, capability)) {
    throw new AppError(403, 'FORBIDDEN', deniedMessage(capability));
  }
  next();
};
