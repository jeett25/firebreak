import { useState } from 'react';
import { useAddNote } from '../api/incidents.js';
import { STATUS_LABEL, formatDateTime } from '../lib/format.js';
import { MutationError } from './MutationError.jsx';

function describe(event) {
  const who = event.actor?.name ?? 'Someone';
  switch (event.type) {
    case 'created':
      return `${who} reported the incident as ${event.to}`;
    case 'status_changed':
      return `${who} moved it from ${STATUS_LABEL[event.from]} to ${STATUS_LABEL[event.to]}`;
    case 'severity_changed':
      return `${who} changed severity from ${event.from} to ${event.to}`;
    case 'commander_assigned':
      return `${who} took command`;
    case 'edited':
      return `${who} ${event.body.charAt(0).toLowerCase()}${event.body.slice(1)}`;
    case 'postmortem_updated':
      return `${who} updated the postmortem`;
    // Firebreak's events. Plain labels for now; Session 4 gives them their own styling.
    case 'agent_finding':
      return `${who} (${event.data?.agent ?? 'agent'}) found something`;
    case 'action_proposed':
      return `${who} proposed ${event.data?.actionType ?? 'an action'}`;
    case 'action_approved':
      return `${who} approved ${event.data?.actionType ?? 'the action'}`;
    case 'action_rejected':
      return `${who} rejected ${event.data?.actionType ?? 'the action'}`;
    case 'action_executed':
      return `${who} ran ${event.data?.actionType ?? 'the action'}`;
    case 'action_verified':
      return `${who} verified the service recovered`;
    case 'action_failed':
      return `${who} reported the action failed`;
    case 'action_undone':
      return `${who} undid ${event.data?.actionType ?? 'the action'}`;
    case 'postmortem_drafted':
      return `${who} drafted a postmortem`;
    case 'ai_escalated':
      return `${who} escalated to a human`;
    default:
      return who;
  }
}

export function Timeline({ incident, timeline }) {
  return (
    <section aria-labelledby="timeline-heading">
      <h2 id="timeline-heading" className="mb-3 text-base font-semibold">
        Timeline
      </h2>
      <ol className="relative border-l border-line pl-5">
        {timeline.map((event) => (
          <li key={event.id} className="relative pb-4 last:pb-2">
            <span
              className={`absolute top-1.5 -left-[25px] size-2 rounded-full ring-4 ring-canvas ${
                event.type === 'note' ? 'bg-muted' : 'bg-ink'
              }`}
              aria-hidden
            />
            <p className="text-sm">
              {event.type === 'note' ? (
                <span className="font-medium">{event.actor?.name}</span>
              ) : (
                describe(event)
              )}
              <time className="ml-2 text-xs text-muted" dateTime={event.createdAt}>
                {formatDateTime(event.createdAt)}
              </time>
            </p>
            {event.body && event.type !== 'edited' && (
              <p className="mt-1 max-w-prose text-sm whitespace-pre-wrap text-ink/85">
                {event.body}
              </p>
            )}
          </li>
        ))}
      </ol>
      {incident.status !== 'closed' && <NoteForm incidentId={incident.id} />}
    </section>
  );
}

function NoteForm({ incidentId }) {
  const [body, setBody] = useState('');
  const addNote = useAddNote(incidentId);

  function submit(e) {
    e.preventDefault();
    if (!body.trim()) return;
    addNote.mutate({ body }, { onSuccess: () => setBody('') });
  }

  return (
    <form onSubmit={submit} className="mt-2 space-y-2">
      <label htmlFor="note" className="sr-only">
        Add a note
      </label>
      <textarea
        id="note"
        rows={2}
        maxLength={2000}
        value={body}
        onChange={(e) => setBody(e.target.value)}
        placeholder="Add a note: what you checked, what you found, what you're trying next"
        className="field"
      />
      <MutationError mutation={addNote} incidentId={incidentId} />
      <button className="btn-secondary" disabled={!body.trim() || addNote.isPending}>
        {addNote.isPending ? 'Adding…' : 'Add note'}
      </button>
    </form>
  );
}
