import { rateLimit } from 'express-rate-limit';
import { isTest } from '../config/env.js';
import { AppError } from '../lib/AppError.js';

const limiter = (limit, windowMinutes, message, extra = {}) =>
  rateLimit({
    windowMs: windowMinutes * 60 * 1000,
    limit,
    standardHeaders: 'draft-8',
    legacyHeaders: false,
    skip: () => isTest,
    handler: () => {
      throw new AppError(429, 'TOO_MANY_REQUESTS', message);
    },
    ...extra,
  });

// General ceiling for any one client, generous enough for the UI's polling.
// Two exemptions, both for traffic that is not a browser:
//  - `/api/auth/check` is Caddy asking on every /agent request, so limiting it
//    would throttle the reverse proxy rather than any user.
//  - a bearer token is a machine with a credential we issued; it is authenticated
//    per request and revocable, and one busy investigation posts many findings
//    from the single Firebreak IP.
export const apiLimiter = limiter(600, 15, 'Too many requests. Slow down and try again shortly', {
  skip: (req) =>
    isTest ||
    req.path === '/auth/check' ||
    (req.get('authorization') ?? '').toLowerCase().startsWith('bearer '),
});

// Password guessing from one address.
export const authIpLimiter = limiter(20, 15, 'Too many attempts. Try again in a few minutes');

// Password guessing against one account from many addresses. Counted per email,
// so a botnet spread across IPs still hits this wall.
export const loginAccountLimiter = limiter(
  10,
  15,
  'Too many sign-in attempts for this account. Try again in a few minutes',
  {
    keyGenerator: (req) =>
      `login:${String(req.body?.email ?? '')
        .trim()
        .toLowerCase()}`,
  },
);
