import { EventEmitter } from 'node:events';

// In-process fan-out from the services that write to the SSE connections that read.
// One emitter, one listener per connection; the incident id is the channel name.
const bus = new EventEmitter();
// Each SSE connection adds a listener, and a busy incident can have many watchers.
bus.setMaxListeners(0);

/**
 * Publish a change on an incident. Call it from `afterCommit`, never before:
 * a browser must not be told about a write that a later abort removes.
 * `event.id` is the cursor the browser sends back as Last-Event-ID after a reconnect.
 */
export function publishIncidentEvent(incidentId, event) {
  bus.emit(String(incidentId), event);
}

export function subscribeToIncident(incidentId, handler) {
  const channel = String(incidentId);
  bus.on(channel, handler);
  return () => bus.off(channel, handler);
}
