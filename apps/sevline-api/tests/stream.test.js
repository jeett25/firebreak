// The live stream. Driven over a real socket rather than supertest, because the response
// never ends -- the thing under test is what arrives while the connection is open.
import http from 'node:http';
import { afterEach, beforeEach, describe, expect, test } from 'vitest';
import { TimelineEvent } from '../src/models/TimelineEvent.js';
import { app, newIncident, signInWithCookie } from './helpers.js';

let server;
let origin;

beforeEach(async () => {
  server = http.createServer(app);
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  origin = `http://127.0.0.1:${server.address().port}`;
});

afterEach(async () => {
  // An SSE response is open by design, so `close()` alone waits for a client that is never
  // going to hang up. Without this the suite stalls for a minute per file and the failure
  // lands on whichever test runs next.
  server.closeAllConnections();
  await new Promise((resolve) => server.close(resolve));
});

/**
 * Open the stream and collect frames until `want` of them have arrived.
 *
 * Returns the parsed frames and a `close`, so a test can keep the connection open while it
 * writes to the incident -- which is the only way to observe a push rather than a replay.
 */
function listen(path, cookie, want, headers = {}) {
  return new Promise((resolve, reject) => {
    const frames = [];
    let buffer = '';
    const req = http.get(`${origin}${path}`, { headers: { Cookie: cookie, ...headers } }, (res) => {
      if (res.statusCode !== 200) {
        res.resume();
        return reject(
          Object.assign(new Error(`status ${res.statusCode}`), { status: res.statusCode }),
        );
      }
      res.setEncoding('utf8');
      res.on('data', (chunk) => {
        buffer += chunk;
        // SSE frames are separated by a blank line.
        const parts = buffer.split('\n\n');
        buffer = parts.pop() ?? '';
        for (const part of parts) {
          const frame = { id: undefined, event: undefined, data: undefined };
          for (const line of part.split('\n')) {
            if (line.startsWith('id:')) frame.id = line.slice(3).trim();
            else if (line.startsWith('event:')) frame.event = line.slice(6).trim();
            else if (line.startsWith('data:')) frame.data = JSON.parse(line.slice(5).trim());
          }
          // The stream opens with `retry: 3000` and keeps itself alive with `: ping`
          // comments. Both are frames on the wire and neither is a message, so counting
          // them would satisfy a test before anything had actually been sent.
          if (frame.data !== undefined) frames.push(frame);
        }
        if (frames.length >= want) resolve({ frames, close: () => req.destroy() });
      });
      res.on('error', reject);
    });
    req.on('error', (err) => {
      if (err.code !== 'ECONNRESET') reject(err);
    });
    setTimeout(() => reject(new Error(`only ${frames.length} of ${want} frames in 8s`)), 8000);
  });
}

describe('the incident stream', { timeout: 20_000 }, () => {
  test('says it is ready, then pushes what commits next', async () => {
    const { agent: responder, cookie } = await signInWithCookie('responder');
    const incident = (await responder.post('/api/incidents').send(newIncident()).expect(201)).body
      .incident;

    // One frame: `ready`. The connection stays open.
    const first = await listen(`/api/incidents/${incident.id}/events`, cookie, 1);
    expect(first.frames[0].data.type).toBe('ready');
    first.close();

    // Now hold the stream open and write to the incident, so the next frame can only have
    // been pushed -- there is nothing to replay.
    const waiting = listen(`/api/incidents/${incident.id}/events`, cookie, 2);
    await new Promise((r) => setTimeout(r, 150));
    await responder
      .post(`/api/incidents/${incident.id}/notes`)
      .send({ body: 'Paging the payments owner.' })
      .expect(201);

    const { frames, close } = await waiting;
    close();
    const timeline = frames.find((f) => f.data?.type === 'timeline');
    expect(timeline).toBeTruthy();
    expect(timeline.id).toBeTruthy(); // only timeline events may be the client's cursor
    expect(JSON.stringify(timeline.data)).toContain('Paging the payments owner.');
  });

  test('a reconnect with Last-Event-ID loses nothing', async () => {
    const { agent: responder, cookie } = await signInWithCookie('responder');
    const incident = (await responder.post('/api/incidents').send(newIncident()).expect(201)).body
      .incident;

    await responder.post(`/api/incidents/${incident.id}/notes`).send({ body: 'first' }).expect(201);

    // The cursor is a timeline event id -- taken from the timeline, not from the stream: a
    // fresh connection replays nothing and its `ready` frame deliberately carries no id,
    // precisely so it can never become a client's cursor.
    const seen = await TimelineEvent.findOne({}).sort({ _id: -1 });
    const cursor = String(seen._id);

    // Written while nobody is listening: this is the dropped-connection case.
    await responder
      .post(`/api/incidents/${incident.id}/notes`)
      .send({ body: 'second' })
      .expect(201);
    await responder.post(`/api/incidents/${incident.id}/notes`).send({ body: 'third' }).expect(201);

    // Reconnect from the last id the client saw. Everything newer is replayed before `ready`.
    const { frames, close } = await listen(`/api/incidents/${incident.id}/events`, cookie, 3, {
      'Last-Event-ID': cursor,
    });
    close();
    const text = JSON.stringify(frames);
    expect(text).toContain('second');
    expect(text).toContain('third');
  });

  test('an unknown incident is a 404, not an open stream', async () => {
    const { cookie } = await signInWithCookie('responder');
    await expect(
      listen('/api/incidents/6b2c31b775457e9410e2f67a/events', cookie, 1),
    ).rejects.toMatchObject({ status: 404 });
  });

  test('the stream needs a credential', async () => {
    const { agent: responder } = await signInWithCookie('responder');
    const incident = (await responder.post('/api/incidents').send(newIncident()).expect(201)).body
      .incident;
    await expect(listen(`/api/incidents/${incident.id}/events`, '', 1)).rejects.toMatchObject({
      status: 401,
    });
  });
});
