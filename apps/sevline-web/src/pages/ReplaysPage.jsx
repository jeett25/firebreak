import { History } from 'lucide-react';
import { Link } from 'react-router';
import { useReplays } from '../api/replays.js';
import { formatElapsed } from '../lib/format.js';
import { EmptyState, SeverityBadge, Table, Tbody, Td, Th, Thead, Time, Tr } from '../ui/index.js';

/**
 * Recorded runs (DESIGN.md §4: "a list of recorded incidents").
 *
 * A recording is made by hand, which is why this list can be short and still be right: the
 * first week of this project produced a great many runs started by warm-up false alarms, and
 * a page that listed every run would be a page listing those.
 *
 * The table says what a reader needs to choose between recordings: which incident, which
 * architecture investigated it (the single-agent baseline is recorded too, and comparing the
 * two is the point of having it), how long it took and what it cost.
 */
export function ReplaysPage() {
  const { data, error, isPending } = useReplays();
  const replays = data?.replays ?? [];

  return (
    <div className="space-y-4">
      <header className="space-y-1">
        <h1 className="text-xl font-medium tracking-[var(--tracking-title)] text-ink">Replays</h1>
        <p className="max-w-prose text-sm text-muted">
          Finished investigations, recorded event by event. Opening one plays it back through the
          same panel the responder watched live.
        </p>
      </header>

      {error && (
        <EmptyState
          icon={History}
          title={
            error.message === 'unreachable'
              ? 'Firebreak is unreachable, so there are no recordings to list.'
              : 'Could not load the recordings.'
          }
          hint="Sevline is unaffected: incidents, timelines and approvals all keep working."
          className="panel px-4"
        />
      )}

      {!error && !isPending && replays.length === 0 && (
        <EmptyState
          icon={History}
          title="No runs have been recorded yet."
          hint="Record one with `python -m firebreak.replays record <run_id>` inside the firebreak container. Recording is deliberate: a run is kept because somebody decided it was worth showing."
          className="panel px-4"
        />
      )}

      {replays.length > 0 && (
        <Table>
          <Thead>
            <Tr>
              <Th>Incident</Th>
              <Th>What it was</Th>
              <Th>Agents</Th>
              <Th align="right">Findings</Th>
              <Th align="right">Events</Th>
              <Th align="right">Took</Th>
              <Th align="right">Cost</Th>
              <Th align="right">Recorded</Th>
            </Tr>
          </Thead>
          <Tbody>
            {replays.map((replay) => (
              <Tr key={replay.id} interactive>
                <Td>
                  <Link
                    to={`/replays/${replay.id}`}
                    className="mono text-sm text-ink underline-offset-2 hover:underline"
                  >
                    {replay.incident || replay.id}
                  </Link>
                </Td>
                <Td>
                  <div className="flex items-center gap-2">
                    <SeverityBadge severity={replay.severity} />
                    <span className="min-w-0 truncate text-ink">{replay.title}</span>
                  </div>
                  {replay.headline && (
                    <p className="mt-0.5 line-clamp-1 text-xs text-muted">{replay.headline}</p>
                  )}
                </Td>
                <Td>
                  <span className="text-xs text-muted">
                    {replay.variant === 'single' ? 'Single agent (baseline)' : 'Commander + 4'}
                  </span>
                </Td>
                <Td align="right" className="mono text-sm">
                  {replay.findings}
                </Td>
                <Td align="right" className="mono text-sm text-muted">
                  {replay.eventCount}
                </Td>
                <Td align="right" className="mono text-sm">
                  {formatElapsed(replay.durationMs)}
                </Td>
                <Td align="right" className="mono text-sm text-muted">
                  ${replay.usd.toFixed(4)}
                </Td>
                <Td align="right" className="text-xs text-muted">
                  <Time value={replay.recordedAt} />
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      )}
    </div>
  );
}

export default ReplaysPage;
