import { isProd } from '../config/env.js';
import { AUTH_COOKIE } from '../middleware/auth.js';
import * as auth from '../services/authService.js';

// httpOnly: page scripts can't read the token, so XSS can't steal it.
// sameSite=lax: the browser won't attach it to cross-site POSTs (CSRF).
const cookieOptions = {
  httpOnly: true,
  sameSite: 'lax',
  secure: isProd,
  path: '/',
};

function startSession(res, user) {
  res.cookie(AUTH_COOKIE, auth.signToken(user), {
    ...cookieOptions,
    maxAge: auth.SESSION_HOURS * 60 * 60 * 1000,
  });
}

export async function register(req, res) {
  const user = await auth.register(req.valid.body);
  startSession(res, user);
  res.status(201).json({ user });
}

export async function login(req, res) {
  const user = await auth.login(req.valid.body);
  startSession(res, user);
  res.json({ user });
}

export function logout(_req, res) {
  res.clearCookie(AUTH_COOKIE, cookieOptions);
  res.status(204).end();
}

export function me(req, res) {
  res.json({ user: req.user });
}

// Caddy's forward_auth calls this before proxying anything under /agent. Any
// non-2xx answer blocks the request, so a broken check fails closed.
// The headers let Firebreak know who is asking without parsing the cookie itself.
export function check(req, res) {
  res.set('X-Sevline-User', String(req.user._id));
  res.set('X-Sevline-Role', req.user.role);
  res.status(204).end();
}
