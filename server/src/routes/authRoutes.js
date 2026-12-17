import { Router } from 'express';
import { rateLimit } from 'express-rate-limit';
import { loginSchema, registerSchema } from '@sevline/shared';
import * as ctrl from '../controllers/authController.js';
import { requireAuth } from '../middleware/auth.js';
import { validate } from '../middleware/validate.js';
import { AppError } from '../lib/AppError.js';

// Slows down password guessing: 20 attempts per IP per 15 minutes.
const authLimiter = rateLimit({
  windowMs: 15 * 60 * 1000,
  limit: 20,
  standardHeaders: 'draft-8',
  legacyHeaders: false,
  skip: () => process.env.NODE_ENV === 'test',
  handler: () => {
    throw new AppError(429, 'TOO_MANY_ATTEMPTS', 'Too many attempts. Try again in a few minutes');
  },
});

export const authRoutes = Router()
  .post('/register', authLimiter, validate(registerSchema), ctrl.register)
  .post('/login', authLimiter, validate(loginSchema), ctrl.login)
  .post('/logout', ctrl.logout)
  .get('/me', requireAuth, ctrl.me);
