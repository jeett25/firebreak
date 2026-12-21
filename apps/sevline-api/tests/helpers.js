import request from 'supertest';
import { createApp } from '../src/app.js';
import { User } from '../src/models/User.js';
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
