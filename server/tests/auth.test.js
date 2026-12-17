import request from 'supertest';
import { describe, expect, it } from 'vitest';
import { app, signIn } from './helpers.js';

describe('auth', () => {
  it('registers a reporter, sets an httpOnly cookie and never returns the hash', async () => {
    const res = await request(app)
      .post('/api/auth/register')
      .send({ name: 'Asha Verma', email: ' Asha@Example.com ', password: 'long-enough-pw' })
      .expect(201);

    expect(res.body.user).toMatchObject({ email: 'asha@example.com', role: 'reporter' });
    expect(res.body.user.passwordHash).toBeUndefined();
    expect(res.headers['set-cookie'][0]).toMatch(/sevline_token=.+HttpOnly/i);
  });

  it('ignores a role sent by the client during registration', async () => {
    const res = await request(app)
      .post('/api/auth/register')
      .send({
        name: 'Eve',
        email: 'eve@example.com',
        password: 'long-enough-pw',
        role: 'responder',
      })
      .expect(201);
    expect(res.body.user.role).toBe('reporter');
  });

  it('rejects a duplicate email with 409', async () => {
    const body = { name: 'Asha', email: 'asha@example.com', password: 'long-enough-pw' };
    await request(app).post('/api/auth/register').send(body).expect(201);
    const res = await request(app).post('/api/auth/register').send(body).expect(409);
    expect(res.body.error.code).toBe('EMAIL_TAKEN');
  });

  it('returns field-level validation errors', async () => {
    const res = await request(app)
      .post('/api/auth/register')
      .send({ name: 'A', email: 'not-an-email', password: 'short' })
      .expect(400);
    expect(res.body.error.code).toBe('VALIDATION_ERROR');
    expect(res.body.error.details.map((d) => d.field).sort()).toEqual([
      'email',
      'name',
      'password',
    ]);
  });

  it('uses the same message for an unknown email and a wrong password', async () => {
    await signIn('reporter', 'known user');
    const unknown = await request(app)
      .post('/api/auth/login')
      .send({ email: 'nobody@test.dev', password: 'whatever' })
      .expect(401);
    const wrong = await request(app)
      .post('/api/auth/login')
      .send({ email: 'known.user@test.dev', password: 'wrong-password' })
      .expect(401);
    expect(unknown.body.error.message).toBe(wrong.body.error.message);
  });

  it('protects routes and ends the session on logout', async () => {
    await request(app).get('/api/auth/me').expect(401);
    const agent = await signIn('responder');
    await agent.get('/api/auth/me').expect(200);
    await agent.post('/api/auth/logout').expect(204);
    await agent.get('/api/auth/me').expect(401);
  });

  it('rejects a tampered token', async () => {
    const res = await request(app)
      .get('/api/auth/me')
      .set('Cookie', 'sevline_token=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.forged')
      .expect(401);
    expect(res.body.error.code).toBe('UNAUTHENTICATED');
  });
});
