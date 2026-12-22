import { Router } from 'express';
import { loginSchema, registerSchema } from '@sevline/shared';
import * as ctrl from '../controllers/authController.js';
import { requireAuth } from '../middleware/auth.js';
import { authIpLimiter, loginAccountLimiter } from '../middleware/rateLimits.js';
import { validate } from '../middleware/validate.js';

export const authRoutes = Router()
  .post('/register', authIpLimiter, validate(registerSchema), ctrl.register)
  .post('/login', authIpLimiter, loginAccountLimiter, validate(loginSchema), ctrl.login)
  .post('/logout', ctrl.logout)
  .get('/me', requireAuth, ctrl.me)
  .get('/check', requireAuth, ctrl.check);
