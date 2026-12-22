import mongoose from 'mongoose';
import { notFound } from '../lib/AppError.js';
import { subscribeToIncident } from '../lib/incidentEvents.js';
import { openStream } from '../lib/sse.js';
import { Incident } from '../models/Incident.js';
import { TimelineEvent } from '../models/TimelineEvent.js';

/**
 * Live stream of one incident: new timeline events and incident changes, pushed as
 * they commit instead of polled. Replaces the client's 10-second poll (the client
 * keeps polling until Session 4 moves it over).
 *
 * Reconnection: the browser sends back the id of the last message it received as
 * `Last-Event-ID`. Everything newer is replayed from the timeline before the live
 * subscription starts, so a dropped connection loses nothing.
 */
export async function streamIncident(req, res) {
  const { id } = req.params;
  if (!mongoose.isValidObjectId(id)) throw notFound('Incident');
  const incident = await Incident.findById(id).select('_id');
  if (!incident) throw notFound('Incident');

  const { send, close } = openStream(req, res);

  // Subscribe before the catch-up query, so an event committing during the replay
  // is queued rather than lost. Duplicates are harmless: the client keys on id.
  const unsubscribe = subscribeToIncident(id, (message) =>
    send({
      type: message.type,
      // Only timeline events are replayable from the database, so only they may
      // become the client's Last-Event-ID. An incident snapshot carries its id in
      // the body for deduplication, but never as the stream cursor.
      id: message.type === 'timeline' ? message.id : undefined,
      data: message,
    }),
  );
  req.on('close', unsubscribe);

  const lastEventId = req.get('last-event-id') ?? req.query.lastEventId;
  if (lastEventId && mongoose.isValidObjectId(lastEventId)) {
    const missed = await TimelineEvent.find({
      incident: incident._id,
      // ObjectIds start with a timestamp and increase, so "greater than" is "after".
      _id: { $gt: new mongoose.Types.ObjectId(String(lastEventId)) },
    })
      .sort({ _id: 1 })
      .limit(200)
      .populate('actor', 'name role');
    for (const event of missed) {
      send({ type: 'timeline', id: String(event._id), data: { type: 'timeline', event } });
    }
  }

  send({ type: 'ready', data: { type: 'ready', incidentId: id } });

  // Express would otherwise consider the handler finished and the response open
  // forever with no cleanup; `close` is wired to the request's own close event.
  res.on('error', close);
}
