import { AGENT_EVENT_TYPES } from './timeline/eventTypes.js';
import { Fragment, useMemo, useState } from 'react';
import { useAddNote } from '../api/incidents.js';
import { dayKey, formatDayLabel } from '../lib/format.js';
import { Button } from '../ui/Button.jsx';
import { Tabs, TabsList, TabsTrigger } from '../ui/Tabs.jsx';
import { Textarea } from '../ui/Input.jsx';
import { EmptyState } from '../ui/EmptyState.jsx';
import { MutationError } from './MutationError.jsx';
import { TimelineEntry } from './timeline/TimelineEntry.jsx';

/**
 * Human and agent activity in one stream (DESIGN.md §4). One stream rather than two
 * panels on purpose: the point of the product is that the agent's work sits in the same
 * audit trail as a person's, so "who found this" is answered by reading down the page.
 *
 * Events arrive through `useIncidentStream`, which writes them into the same query cache
 * entry this reads from, so a pushed event and a refetch cannot disagree.
 */
export function Timeline({ incident, timeline, streamStatus = 'connecting', onEvidenceClick }) {
  const [filter, setFilter] = useState('all');

  const counts = useMemo(() => {
    const agent = timeline.filter((e) => AGENT_EVENT_TYPES.includes(e.type)).length;
    return { all: timeline.length, people: timeline.length - agent, firebreak: agent };
  }, [timeline]);

  const shown = useMemo(() => {
    if (filter === 'all') return timeline;
    const wantAgent = filter === 'firebreak';
    return timeline.filter((e) => AGENT_EVENT_TYPES.includes(e.type) === wantAgent);
  }, [timeline, filter]);

  return (
    <section aria-labelledby="timeline-heading" className="min-w-0">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <h2 id="timeline-heading" className="text-md font-semibold">
          Timeline
        </h2>
        <Tabs value={filter} onValueChange={setFilter}>
          <TabsList className="border-b-0">
            <TabsTrigger value="all" count={counts.all}>
              All
            </TabsTrigger>
            <TabsTrigger value="people" count={counts.people}>
              People
            </TabsTrigger>
            <TabsTrigger value="firebreak" count={counts.firebreak}>
              Firebreak
            </TabsTrigger>
          </TabsList>
        </Tabs>
      </div>

      {shown.length === 0 ? (
        <div className="panel">
          <EmptyState
            title={
              filter === 'firebreak'
                ? 'Firebreak has not touched this incident.'
                : 'Nothing here yet.'
            }
            hint={
              filter === 'firebreak'
                ? 'Incidents opened by a person are not investigated automatically.'
                : undefined
            }
          />
        </div>
      ) : (
        <ol className="relative">
          {/* One continuous rail behind the markers, rather than a border on each row:
              a per-row border leaves a hairline gap at every boundary. */}
          <span aria-hidden className="absolute top-2 bottom-2 left-[3.5px] w-px bg-line" />
          {shown.map((event, i) => (
            <Fragment key={event.id}>
              {/* The rows show clock times, so the day has to be stated somewhere or
                  "9:49:01 PM" is ambiguous the moment an incident crosses midnight --
                  which this one did. */}
              {(i === 0 || dayKey(event.createdAt) !== dayKey(shown[i - 1].createdAt)) && (
                <li className="relative mb-2 flex items-center gap-2 pl-6 first:mt-0">
                  <span className="meta">{formatDayLabel(event.createdAt)}</span>
                  <span aria-hidden className="h-px flex-1 bg-line" />
                </li>
              )}
              <TimelineEntry event={event} onEvidenceClick={onEvidenceClick} />
            </Fragment>
          ))}
        </ol>
      )}

      {/* A dropped stream is worth saying once, quietly: the page falls back to polling,
          so it is stale by seconds rather than broken. */}
      {streamStatus === 'offline' && (
        <p className="mt-3 text-xs text-subtle">
          Live updates are disconnected. This timeline is refreshing on a timer instead.
        </p>
      )}

      {incident.status !== 'closed' && <NoteForm incidentId={incident.id} />}
    </section>
  );
}

function NoteForm({ incidentId }) {
  const [body, setBody] = useState('');
  const addNote = useAddNote(incidentId);
  const empty = !body.trim();

  function submit(event) {
    event.preventDefault();
    if (empty || addNote.isPending) return;
    addNote.mutate({ body }, { onSuccess: () => setBody('') });
  }

  return (
    <form onSubmit={submit} className="mt-4 grid gap-2">
      <label htmlFor="note" className="sr-only">
        Add a note
      </label>
      <Textarea
        id="note"
        rows={2}
        maxLength={2000}
        value={body}
        onChange={(e) => setBody(e.target.value)}
        placeholder="What you checked, what you found, what you're trying next"
      />
      <MutationError mutation={addNote} incidentId={incidentId} />
      <div className="flex items-center gap-3">
        <Button type="submit" variant="secondary" disabled={empty} loading={addNote.isPending}>
          Add note
        </Button>
        <span className="text-xs text-subtle">{2000 - body.length} characters left</span>
      </div>
    </form>
  );
}
