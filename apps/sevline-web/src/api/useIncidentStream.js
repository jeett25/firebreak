import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { ACTION_EVENT_TYPES } from '../components/timeline/eventTypes.js';

/**
 * Live timeline for one incident over the SSE endpoint Session 2 added
 * (`GET /api/incidents/:id/events`).
 *
 * The stream writes straight into the TanStack Query cache rather than holding its own
 * copy of the timeline, so the page has exactly one source of truth and a reload, a
 * mutation and a pushed event all converge on the same data (DESIGN.md §6).
 *
 * Returns `{ status }`: 'connecting' | 'live' | 'offline'. The caller keeps polling
 * while the status is anything but 'live' — the stream is an optimisation, never the
 * only way the page learns about a change.
 */
export function useIncidentStream(incidentId, { enabled = true } = {}) {
  const qc = useQueryClient();
  const [status, setStatus] = useState('connecting');
  // Ids already applied, so a reconnect that replays from Last-Event-ID cannot insert
  // the same timeline row twice.
  const seen = useRef(new Set());

  useEffect(() => {
    if (!enabled || !incidentId) return;
    seen.current = new Set();

    // Same-origin: the session cookie goes with it, which is why there is no token here.
    const source = new EventSource(`/api/incidents/${incidentId}/events`);
    const key = ['incident', incidentId];

    const onTimeline = (message) => {
      const event = JSON.parse(message.data).event;
      if (!event || seen.current.has(event.id)) return;
      seen.current.add(event.id);
      // An action event means the ActionRequest behind the approval card has moved: approved,
      // executed, verified, undone, expired. The card's own query polls every 20 seconds,
      // which is fine for a proposal sitting still and far too slow for a fix running in front
      // of someone -- "Approve" has to stop being a button the moment somebody else presses
      // it. The event only says *that* it changed, so this refetches rather than patching:
      // the timeline event carries an id and a type, not the action's new version.
      if (ACTION_EVENT_TYPES.includes(event.type)) {
        qc.invalidateQueries({ queryKey: ['incident', incidentId, 'actions'] });
        if (event.data?.actionId) {
          qc.invalidateQueries({ queryKey: ['action', event.data.actionId] });
        }
      }
      qc.setQueryData(key, (current) => {
        if (!current) return current;
        if (current.timeline.some((e) => e.id === event.id)) return current;
        // Sorted by creation time, because a catch-up replay can arrive out of order
        // relative to a live event that landed while the replay was still running.
        const timeline = [...current.timeline, event].sort(
          (a, b) => new Date(a.createdAt) - new Date(b.createdAt),
        );
        return { ...current, timeline };
      });
    };

    const onIncident = (message) => {
      const incident = JSON.parse(message.data).incident;
      if (!incident) return;
      qc.setQueryData(key, (current) => {
        // A snapshot older than what we already hold would roll the version backwards
        // and make the next write look like a conflict.
        if (current?.incident && incident.version < current.incident.version) return current;
        return current ? { ...current, incident } : current;
      });
      qc.invalidateQueries({ queryKey: ['incidents'], exact: false });
    };

    source.addEventListener('timeline', onTimeline);
    source.addEventListener('incident', onIncident);
    source.addEventListener('ready', () => setStatus('live'));
    // EventSource reconnects on its own with the `retry` interval the server sends, so
    // this only reports the state; it must not close and rebuild the connection.
    source.onerror = () =>
      setStatus(source.readyState === EventSource.CLOSED ? 'offline' : 'connecting');

    return () => {
      source.close();
      setStatus('connecting');
    };
  }, [incidentId, enabled, qc]);

  return { status };
}
