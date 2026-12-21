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
export const apiLimiter = limiter(600, 15, 'Too many requests. Slow down and try again shortly');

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
