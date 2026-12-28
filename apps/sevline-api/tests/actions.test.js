// An ActionRequest is the only route by which anything in this system changes production, so
// its state machine is the safety boundary. These tests pin the properties that boundary rests
// on, and each one is a thing that would be a real incident if it broke.
import { describe, expect, test } from 'vitest';
import { ActionRequest } from '../src/models/ActionRequest.js';
import { Incident } from '../src/models/Incident.js';
import { TimelineEvent } from '../src/models/TimelineEvent.js';
import { WebhookDelivery } from '../src/models/WebhookDelivery.js';
import { agentToken, app, newAction, newIncident, signIn } from './helpers.js';
import request from 'supertest';

async function openIncident(agent, overrides) {
  const res = await agent.post('/api/incidents').send(newIncident(overrides)).expect(201);
  return res.body.incident;
}

// The agent proposes; a person decides. Both halves are exercised the way they really happen:
// the proposal over a bearer token, the decision over a session cookie.
async function proposal(overrides = {}) {
  const responder = await signIn('responder');
  const incident = await openIncident(responder);
  const { token } = await agentToken();
  const res = await request(app)
    .post(`/api/incidents/${incident.id}/actions`)
    .set('Authorization', `Bearer ${token}`)
    .send(newAction(overrides))
    .expect(201);
  return { responder, incident, action: res.body.action };
}

describe('proposing an action', () => {
  test('a tier 2 proposal waits for a person and says so on the incident', async () => {
    const { incident, action } = await proposal({ tier: 2 });
    expect(action.status).toBe('proposed');
    // The badge a responder sees has to move, or the approval is invisible.
    const after = await Incident.findById(incident.id);
    expect(after.aiStatus).toBe('awaiting_approval');
  });

  test('a tier 1 proposal is approved by policy, not by a person', async () => {
    const { incident, action } = await proposal({ tier: 1 });
    expect(action.status).toBe('auto_approved');
    const after = await Incident.findById(incident.id);
    expect(after.aiStatus).not.toBe('awaiting_approval');
  });

  test('a retried proposal returns the first one instead of asking twice', async () => {
    const responder = await signIn('responder');
    const incident = await openIncident(responder);
    const { token } = await agentToken();
    const body = newAction();

    const first = await request(app)
      .post(`/api/incidents/${incident.id}/actions`)
      .set('Authorization', `Bearer ${token}`)
      .send(body)
      .expect(201);
    // Same idempotency key: a network timeout on the agent's side must not put a second
    // approval card in front of a human for the same fix.
    const again = await request(app)
      .post(`/api/incidents/${incident.id}/actions`)
      .set('Authorization', `Bearer ${token}`)
      .send(body)
      .expect(200);

    expect(again.body.action.id).toBe(first.body.action.id);
    expect(await ActionRequest.countDocuments({})).toBe(1);
  });

  test('a closed incident takes no proposals', async () => {
    const responder = await signIn('responder');
    const incident = await openIncident(responder, { severity: 'SEV3' });
    await Incident.updateOne({ _id: incident.id }, { $set: { status: 'closed' } });
    const { token } = await agentToken();
    const res = await request(app)
      .post(`/api/incidents/${incident.id}/actions`)
      .set('Authorization', `Bearer ${token}`)
      .send(newAction())
      .expect(422);
    expect(res.body.error.code).toBe('INCIDENT_CLOSED');
  });
});

describe('deciding an action', () => {
  test('approval records the decider, the timeline row and the webhook together', async () => {
    const { responder, action } = await proposal();
    const res = await responder
      .post(`/api/actions/${action.id}/decision`)
      .send({ decision: 'approve', reason: 'Matches the change feed.', version: action.version })
      .expect(200);

    expect(res.body.action.status).toBe('approved');
    expect(res.body.action.decidedBy).toBeTruthy();

    // The three writes are one transaction. Asserting all three is the point: a decision a
    // human made that never reached Firebreak is a paused run nobody can explain.
    const events = await TimelineEvent.find({ type: 'action_approved' });
    expect(events).toHaveLength(1);
    const hooks = await WebhookDelivery.find({ event: 'action.approved' });
    expect(hooks).toHaveLength(1);
    expect(hooks[0].payload.actionId).toBe(String(action.id));
  });

  test('a rejection must say why', async () => {
    const { responder, action } = await proposal();
    // 400, not 422: the schema refuses it as a malformed request before any rule is
    // consulted, which is the right layer -- "reject with no reason" is not a state the
    // service should have to have an opinion about.
    await responder
      .post(`/api/actions/${action.id}/decision`)
      .send({ decision: 'reject', reason: '', version: action.version })
      .expect(400);
    // ...and with a reason it goes through, with its own webhook.
    await responder
      .post(`/api/actions/${action.id}/decision`)
      .send({ decision: 'reject', reason: 'Wrong service.', version: action.version })
      .expect(200);
    expect(await WebhookDelivery.countDocuments({ event: 'action.rejected' })).toBe(1);
  });

  test('two responders deciding at once: exactly one wins', async () => {
    const { responder, action } = await proposal();
    const second = await signIn('responder', 'second responder');

    const [a, b] = await Promise.allSettled([
      responder
        .post(`/api/actions/${action.id}/decision`)
        .send({ decision: 'approve', reason: 'ok', version: action.version }),
      second
        .post(`/api/actions/${action.id}/decision`)
        .send({ decision: 'reject', reason: 'not ok', version: action.version }),
    ]);

    const codes = [a, b].map((r) => r.value?.status).sort();
    // The compare-and-set is on version *and* status, so the loser matches nothing. Whether
    // it is reported as a conflict or a refused transition, it must not be a second decision.
    expect(codes[0]).toBe(200);
    expect([409, 422]).toContain(codes[1]);
    const decided = await ActionRequest.findById(action.id);
    expect(['approved', 'rejected']).toContain(decided.status);
    expect(await WebhookDelivery.countDocuments({})).toBe(1);
  });

  test('a stale version is a conflict, not a decision', async () => {
    const { responder, action } = await proposal();
    await responder
      .post(`/api/actions/${action.id}/decision`)
      .send({ decision: 'approve', reason: 'ok', version: action.version + 5 })
      .expect(409);
    expect((await ActionRequest.findById(action.id)).status).toBe('proposed');
  });

  test('an already decided action cannot be decided again', async () => {
    const { responder, action } = await proposal();
    await responder
      .post(`/api/actions/${action.id}/decision`)
      .send({ decision: 'approve', reason: 'ok', version: action.version })
      .expect(200);
    const fresh = await ActionRequest.findById(action.id);
    const res = await responder
      .post(`/api/actions/${action.id}/decision`)
      .send({ decision: 'reject', reason: 'changed my mind', version: fresh.version })
      .expect(422);
    expect(res.body.error.code).toBe('INVALID_ACTION_TRANSITION');
  });
});
