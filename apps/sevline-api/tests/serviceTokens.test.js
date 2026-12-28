// Machine auth, and the rule it exists to enforce: "Agents never get write access" (CLAUDE.md).
// The agent is a real user with a real credential and a deliberately short capability list, not
// a bypass path -- so these tests are as much about what the token *cannot* do.
import { describe, expect, test } from 'vitest';
import request from 'supertest';
import { ROLE_CAPABILITIES } from '@sevline/shared';
import { ServiceToken, generateToken, hashToken } from '../src/models/ServiceToken.js';
import { agentToken, app, newAction, newIncident, signIn } from './helpers.js';

describe('a service token as a credential', () => {
  test('authenticates, and the plaintext is never stored', async () => {
    const { token, record } = await agentToken();
    await request(app).get('/api/incidents').set('Authorization', `Bearer ${token}`).expect(200);

    // Only the hash is kept, so a database dump cannot be replayed as a credential.
    const stored = await ServiceToken.findById(record._id);
    expect(stored.tokenHash).toBe(hashToken(token));
    expect(JSON.stringify(stored.toJSON())).not.toContain(token);
  });

  test('a revoked token stops working immediately', async () => {
    const { token, record } = await agentToken();
    await request(app).get('/api/incidents').set('Authorization', `Bearer ${token}`).expect(200);
    await ServiceToken.updateOne({ _id: record._id }, { $set: { revokedAt: new Date() } });
    // No cache, no grace period: revocation is the only way to stop a leaked token.
    await request(app).get('/api/incidents').set('Authorization', `Bearer ${token}`).expect(401);
  });

  test('an unknown token is refused', async () => {
    await request(app)
      .get('/api/incidents')
      .set('Authorization', `Bearer ${generateToken()}`)
      .expect(401);
  });

  test('no credential at all is refused', async () => {
    await request(app).get('/api/incidents').expect(401);
  });

  test('when both are sent, the bearer token is the one that counts', async () => {
    // A signed-in developer running curl. The explicit credential is the one they meant,
    // and quietly using the cookie instead would let a human's permissions leak into a
    // request the agent appears to have made.
    const responder = await signIn('responder');
    const incident = (await responder.post('/api/incidents').send(newIncident()).expect(201)).body
      .incident;
    const { token } = await agentToken();

    const res = await responder
      .post(`/api/incidents/${incident.id}/actions`)
      .set('Authorization', `Bearer ${token}`)
      .send(newAction())
      .expect(201);
    // Proposed by the agent, not by the responder whose cookie was also on the request.
    expect(res.body.action.requestedBy.role).toBe('agent');
  });
});

describe('what the agent may and may not do', () => {
  test('it can propose, and it cannot decide', async () => {
    const responder = await signIn('responder');
    const incident = (await responder.post('/api/incidents').send(newIncident()).expect(201)).body
      .incident;
    const { token } = await agentToken();

    const action = (
      await request(app)
        .post(`/api/incidents/${incident.id}/actions`)
        .set('Authorization', `Bearer ${token}`)
        .send(newAction())
        .expect(201)
    ).body.action;

    // The whole safety argument in one assertion: the thing that proposes a change to
    // production cannot approve it.
    await request(app)
      .post(`/api/actions/${action.id}/decision`)
      .set('Authorization', `Bearer ${token}`)
      .send({ decision: 'approve', reason: 'me again', version: action.version })
      .expect(403);
  });

  test('it cannot move an incident through its lifecycle', async () => {
    const responder = await signIn('responder');
    const incident = (await responder.post('/api/incidents').send(newIncident()).expect(201)).body
      .incident;
    const { token } = await agentToken();
    await request(app)
      .patch(`/api/incidents/${incident.id}`)
      .set('Authorization', `Bearer ${token}`)
      .send({ severity: 'SEV1', version: incident.version })
      .expect(403);
  });

  test('the capability table itself withholds every decision-shaped permission', async () => {
    // Belt and braces with the route tests above: if someone adds `action:decide` to the
    // agent role, the routes would happily allow it and only this assertion would object.
    const agent = ROLE_CAPABILITIES.agent;
    for (const capability of [
      'action:decide',
      'incident:edit',
      'incident:close',
      'postmortem:accept',
    ]) {
      expect(agent).not.toContain(capability);
    }
  });
});
