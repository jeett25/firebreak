import request from 'supertest';
import { createApp } from '../src/app.js';
import { User } from '../src/models/User.js';
import { ServiceToken, generateToken, hashToken } from '../src/models/ServiceToken.js';
import { hashPassword } from '../src/services/authService.js';

export const app = createApp();

const PASSWORD = 'correct-horse-battery';

// Returns a supertest agent that keeps the session cookie between requests.
export async function signIn(role = 'responder', name = `${role} user`) {
  const email = `${name.replace(/\s+/g, '.')}@test.dev`.toLowerCase();
  await User.create({ name, email, role, passwordHash: await hashPassword(PASSWORD) });
  const agent = request.agent(app);
  await agent.post('/api/auth/login').send({ email, password: PASSWORD }).expect(200);
  return agent;
}

export const newIncident = (overrides = {}) => ({
  title: 'Payments API timing out',
  severity: 'SEV2',
  services: ['payments-api'],
  ...overrides,
});

// A machine caller: the agent user plus a service token, which is how Firebreak talks to
// Sevline. Returns the plaintext token, because that is the only moment it exists -- the
// database keeps the hash and nothing can show it again.
export async function agentToken(name = 'firebreak') {
  const user = await User.create({
    name: 'Firebreak',
    email: `${name}@agent.test.dev`,
    role: 'agent',
    passwordHash: await hashPassword(PASSWORD),
  });
  const token = generateToken();
  const record = await ServiceToken.create({ name, tokenHash: hashToken(token), user: user._id });
  return { token, user, record };
}

// The same sign-in, but the session cookie is handed back as a plain header value too.
// The SSE tests drive a real socket rather than supertest, so they need the cookie itself;
// reaching into the agent's jar is not a supported API and differs between versions.
let seq = 0;

export async function signInWithCookie(role = 'responder', name = `${role} user`) {
  // Unique per call: an SSE test signs in once per test and a left-over user from a test
  // that failed mid-flight would otherwise collide on the unique email index, reporting a
  // duplicate-key error in place of the real failure.
  const email = `${name.replace(/\s+/g, '.')}.${(seq += 1)}@test.dev`.toLowerCase();
  await User.create({ name, email, role, passwordHash: await hashPassword(PASSWORD) });
  const agent = request.agent(app);
  const res = await agent.post('/api/auth/login').send({ email, password: PASSWORD }).expect(200);
  const header = res.headers['set-cookie'];
  const cookie = (Array.isArray(header) ? header : [header])
    .map((c) => String(c).split(';')[0])
    .join('; ');
  return { agent, cookie };
}

export const newAction = (overrides = {}) => ({
  idempotencyKey: `run-1:disable_flag:${Math.random().toString(36).slice(2)}`,
  actionType: 'disable_flag',
  params: { flag: 'paymentFailure' },
  tier: 2,
  rationale: 'The flag moved to 100% minutes before the error ratio did.',
  evidenceRefs: ['f-metrics-payment-error-ratio'],
  blastRadius: 'One flag, for every request in the demo environment.',
  undoPlan: "Set paymentFailure back to '100%'.",
  ...overrides,
});
