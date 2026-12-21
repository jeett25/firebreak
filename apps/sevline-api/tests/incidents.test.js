import mongoose from 'mongoose';
import { describe, expect, it } from 'vitest';
import { TimelineEvent } from '../src/models/TimelineEvent.js';
import { newIncident, signIn } from './helpers.js';

async function openIncident(agent, overrides) {
  const res = await agent.post('/api/incidents').send(newIncident(overrides)).expect(201);
  return res.body.incident;
}

// Helper that always sends the version we last saw, like the UI does.
async function move(agent, incident, to, expectStatus = 200) {
  const res = await agent
    .post(`/api/incidents/${incident.id}/transitions`)
    .send({ to, version: incident.version })
    .expect(expectStatus);
  return res.body.incident ?? res.body;
}

async function command(agent, incident) {
  const res = await agent
    .post(`/api/incidents/${incident.id}/commander`)
    .send({ version: incident.version })
    .expect(200);
  return res.body.incident;
}

describe('incident lifecycle', () => {
  it('runs a SEV2 from report to close and records every step', async () => {
    const reporter = await signIn('reporter', 'Sam Lee');
    const responder = await signIn('responder', 'Priya Raman');

    let inc = await openIncident(reporter);
    expect(inc).toMatchObject({ key: 'INC-1', status: 'investigating', version: 0 });

    inc = await command(responder, inc);
    expect(inc.commander.name).toBe('Priya Raman');
    expect(inc.acknowledgedAt).toBeTruthy();

    inc = await move(responder, inc, 'identified');
    inc = await move(responder, inc, 'monitoring');
    inc = await move(responder, inc, 'resolved');
    expect(inc.resolvedAt).toBeTruthy();

    const pm = await responder
      .put(`/api/incidents/${inc.id}/postmortem`)
      .send({
        summary: 'Payments timed out for 20 minutes',
        rootCause: 'Connection pool exhausted after config change',
        actionItems: [{ title: 'Alert on pool saturation', owner: 'Priya' }],
        version: inc.version,
      })
      .expect(200);
    inc = await move(responder, pm.body.incident, 'closed');
    expect(inc.closedAt).toBeTruthy();

    const { body } = await reporter.get(`/api/incidents/${inc.id}`).expect(200);
    expect(body.timeline.map((e) => e.type)).toEqual([
      'created',
      'commander_assigned',
      'status_changed',
      'status_changed',
      'status_changed',
      'postmortem_updated',
      'status_changed',
    ]);
    expect(body.timeline[2]).toMatchObject({ from: 'investigating', to: 'identified' });
  });

  it('numbers incidents sequentially', async () => {
    const agent = await signIn('reporter');
    const a = await openIncident(agent);
    const b = await openIncident(agent);
    expect([a.key, b.key]).toEqual(['INC-1', 'INC-2']);
  });
});

describe('workflow rules', () => {
  it('requires a commander before leaving investigating', async () => {
    const agent = await signIn('responder');
    const inc = await openIncident(agent);
    const res = await move(agent, inc, 'identified', 422);
    expect(res.error.code).toBe('COMMANDER_REQUIRED');
  });

  it('refuses to skip steps', async () => {
    const agent = await signIn('responder');
    const inc = await command(agent, await openIncident(agent));
    const res = await move(agent, inc, 'resolved', 422);
    expect(res.error.code).toBe('INVALID_TRANSITION');
  });

  it('blocks closing a SEV1 without a postmortem but allows closing a SEV3', async () => {
    const agent = await signIn('responder');
    for (const [severity, expected] of [
      ['SEV1', 422],
      ['SEV3', 200],
    ]) {
      let inc = await command(agent, await openIncident(agent, { severity }));
      for (const s of ['identified', 'monitoring', 'resolved']) inc = await move(agent, inc, s);
      await move(agent, inc, 'closed', expected);
    }
  });

  it('clears resolvedAt when a resolved incident is reopened', async () => {
    const agent = await signIn('responder');
    let inc = await command(agent, await openIncident(agent));
    for (const s of ['identified', 'monitoring', 'resolved', 'investigating']) {
      inc = await move(agent, inc, s);
    }
    expect(inc.resolvedAt).toBeNull();
  });

  it('locks severity after resolution so a postmortem cannot be dodged', async () => {
    const agent = await signIn('responder');
    let inc = await command(agent, await openIncident(agent, { severity: 'SEV1' }));
    for (const s of ['identified', 'monitoring', 'resolved']) inc = await move(agent, inc, s);
    const res = await agent
      .patch(`/api/incidents/${inc.id}`)
      .send({ severity: 'SEV3', version: inc.version })
      .expect(422);
    expect(res.body.error.code).toBe('SEVERITY_LOCKED');
  });

  it('keeps the postmortem requirement when a SEV1 is downgraded before resolving', async () => {
    const agent = await signIn('responder');
    let inc = await command(agent, await openIncident(agent, { severity: 'SEV1' }));
    for (const s of ['identified', 'monitoring']) inc = await move(agent, inc, s);

    const res = await agent
      .patch(`/api/incidents/${inc.id}`)
      .send({ severity: 'SEV4', version: inc.version })
      .expect(200);
    inc = res.body.incident;
    expect(inc).toMatchObject({ severity: 'SEV4', peakSeverity: 'SEV1' });

    inc = await move(agent, inc, 'resolved');
    const close = await move(agent, inc, 'closed', 422);
    expect(close.error.code).toBe('POSTMORTEM_REQUIRED');
  });

  it('makes closed incidents read-only', async () => {
    const agent = await signIn('responder');
    let inc = await command(agent, await openIncident(agent, { severity: 'SEV4' }));
    for (const s of ['identified', 'monitoring', 'resolved', 'closed'])
      inc = await move(agent, inc, s);
    await agent.post(`/api/incidents/${inc.id}/notes`).send({ body: 'late note' }).expect(422);
    await agent
      .patch(`/api/incidents/${inc.id}`)
      .send({ title: 'Renamed after close', version: inc.version })
      .expect(422);
  });
});

describe('concurrent edits', () => {
  it('rejects a write based on a stale version with 409', async () => {
    const alice = await signIn('responder', 'Alice');
    const bob = await signIn('responder', 'Bob');
    const inc = await openIncident(alice);

    // Both load version 0. Alice saves first; Bob's save is based on stale data.
    await alice
      .patch(`/api/incidents/${inc.id}`)
      .send({ severity: 'SEV1', version: 0 })
      .expect(200);
    const res = await bob
      .patch(`/api/incidents/${inc.id}`)
      .send({ severity: 'SEV3', version: 0 })
      .expect(409);
    expect(res.body.error.code).toBe('VERSION_CONFLICT');

    const { body } = await alice.get(`/api/incidents/${inc.id}`);
    expect(body.incident).toMatchObject({ severity: 'SEV1', version: 1 });
  });

  it('reports a stale request as 409 even when the newer state would also break a rule', async () => {
    const alice = await signIn('responder', 'Alice');
    const bob = await signIn('responder', 'Bob');
    const inc = await command(alice, await openIncident(alice));

    await move(alice, inc, 'identified');
    // Bob still sees "investigating" and makes the same move with the old version.
    const res = await move(bob, inc, 'identified', 409);
    expect(res.error.code).toBe('VERSION_CONFLICT');
  });

  it('lets exactly one of two simultaneous transitions win', async () => {
    const alice = await signIn('responder', 'Alice');
    const bob = await signIn('responder', 'Bob');
    const inc = await command(alice, await openIncident(alice));

    const results = await Promise.all([
      alice
        .post(`/api/incidents/${inc.id}/transitions`)
        .send({ to: 'identified', version: inc.version }),
      bob
        .post(`/api/incidents/${inc.id}/transitions`)
        .send({ to: 'identified', version: inc.version }),
    ]);
    expect(results.map((r) => r.status).sort()).toEqual([200, 409]);
  });
});

describe('permissions and validation', () => {
  it('lets reporters open incidents and add notes but not run them', async () => {
    const reporter = await signIn('reporter');
    const inc = await openIncident(reporter);
    await reporter
      .post(`/api/incidents/${inc.id}/notes`)
      .send({ body: 'Seeing this too' })
      .expect(201);
    const res = await reporter
      .post(`/api/incidents/${inc.id}/commander`)
      .send({ version: 0 })
      .expect(403);
    expect(res.body.error.code).toBe('FORBIDDEN');
  });

  it('validates incident input', async () => {
    const agent = await signIn('reporter');
    const res = await agent
      .post('/api/incidents')
      .send({ title: 'x', severity: 'SEV9', services: [] })
      .expect(400);
    expect(res.body.error.details.map((d) => d.field).sort()).toEqual([
      'services',
      'severity',
      'title',
    ]);
  });

  it('returns 404 for unknown and malformed ids', async () => {
    const agent = await signIn('reporter');
    await agent.get(`/api/incidents/${new mongoose.Types.ObjectId()}`).expect(404);
    await agent.get('/api/incidents/not-an-id').expect(404);
  });

  it('rejects absurd page numbers instead of passing them to the database', async () => {
    const agent = await signIn('reporter');
    await agent.get('/api/incidents?page=1e308').expect(400);
  });

  it('returns a clean 400 for malformed JSON', async () => {
    const agent = await signIn('reporter');
    const res = await agent
      .post('/api/incidents')
      .set('Content-Type', 'application/json')
      .send('{"title":')
      .expect(400);
    expect(res.body.error.code).toBe('INVALID_JSON');
  });
});

describe('list, search and stats', () => {
  it('filters by open status and finds incidents by key', async () => {
    const agent = await signIn('responder');
    const a = await openIncident(agent, { title: 'Queue backlog growing', severity: 'SEV4' });
    let b = await command(agent, await openIncident(agent, { severity: 'SEV4' }));
    for (const s of ['identified', 'monitoring', 'resolved']) b = await move(agent, b, s);

    const open = await agent.get('/api/incidents?status=open').expect(200);
    expect(open.body.items.map((i) => i.key)).toEqual([a.key]);

    const byKey = await agent.get(`/api/incidents?q=${b.key}`).expect(200);
    expect(byKey.body.items.map((i) => i.key)).toEqual([b.key]);

    const byText = await agent.get('/api/incidents?q=backlog').expect(200);
    expect(byText.body.total).toBe(1);
  });

  it('treats regex characters in search as plain text', async () => {
    const agent = await signIn('reporter');
    await openIncident(agent);
    const res = await agent.get('/api/incidents?q=.*').expect(200);
    expect(res.body.total).toBe(0);
  });

  it('reports open counts and mean times', async () => {
    const agent = await signIn('responder');
    let inc = await command(agent, await openIncident(agent, { severity: 'SEV1' }));
    for (const s of ['identified', 'monitoring', 'resolved']) inc = await move(agent, inc, s);
    await openIncident(agent, { severity: 'SEV2' });

    const { body } = await agent.get('/api/stats').expect(200);
    expect(body.openBySeverity).toEqual({ SEV2: 1 });
    expect(body.awaitingPostmortem).toBe(1);
    expect(body.incidentsInWindow).toBe(2);
    expect(body.mttrMs).toBeGreaterThanOrEqual(0);

    await agent
      .put(`/api/incidents/${inc.id}/postmortem`)
      .send({ summary: 'Timed out', rootCause: 'Pool exhausted', version: inc.version })
      .expect(200);
    const after = await agent.get('/api/stats').expect(200);
    expect(after.body.awaitingPostmortem).toBe(0);
  });
});

describe('timeline', () => {
  it('cannot be edited or deleted through the model', async () => {
    const agent = await signIn('reporter');
    const inc = await openIncident(agent);
    await expect(
      TimelineEvent.updateOne({ incident: inc.id }, { body: 'rewritten' }),
    ).rejects.toThrow('cannot be modified');
    await expect(TimelineEvent.deleteMany({ incident: inc.id })).rejects.toThrow(
      'cannot be modified',
    );
  });
});
