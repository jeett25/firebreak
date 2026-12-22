import { SEVERITIES } from '@sevline/shared/incident.js';
import cn from 'clsx';
import { useStats } from '../api/incidents.js';
import { formatDuration } from '../lib/format.js';
import { InlineError } from './incidents/InlineError.jsx';
import { Skeleton, Tooltip } from '../ui/index.js';

// Every tile is this tall whether it holds a number or a skeleton, so the table below
// never moves while the stats load (DESIGN.md §6: no layout shift).
const TILE = 'panel flex h-[74px] flex-col justify-between px-3 py-2';

function Tile({ label, hint, children, className }) {
  return (
    <div className={cn(TILE, className)}>
      <div className="meta flex items-center gap-1">
        {hint ? (
          <Tooltip content={hint}>
            <span tabIndex={0} className="rounded-sm border-b border-dotted border-line-strong">
              {label}
            </span>
          </Tooltip>
        ) : (
          label
        )}
      </div>
      {children}
    </div>
  );
}

// Written out rather than built from the severity name: Tailwind only emits classes
// it can see as whole strings.
const SEVERITY_TEXT = {
  SEV1: 'text-sev1',
  SEV2: 'text-sev2',
  SEV3: 'text-sev3',
  SEV4: 'text-sev4',
};

const Figure = ({ children, muted }) => (
  <span className={cn('mono text-lg leading-none', muted ? 'text-subtle' : 'text-ink')}>
    {children}
  </span>
);

/**
 * The four numbers an on-call engineer checks before reading any row: what is open and
 * how bad, what paperwork is owed, and how the last window went. The severity counts
 * double as filters, which is the fastest path from "two SEV1s" to those two rows.
 */
export function StatsBar({ severity, onSeverity }) {
  const { data, error, isPending, refetch } = useStats();

  if (error) {
    return <InlineError error={error} onRetry={refetch} className="mb-3" />;
  }

  const open = data?.openBySeverity ?? {};

  return (
    <div className="mb-3 grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-6">
      <div className={cn(TILE, 'col-span-2 md:col-span-4 xl:col-span-2')}>
        <div className="meta flex items-center justify-between">
          <span>Open now</span>
          {data && <span className="normal-case">last {data.windowDays} days</span>}
        </div>
        {isPending ? (
          <Skeleton className="h-7" />
        ) : (
          <div className="flex items-end gap-1.5">
            {SEVERITIES.map((s) => {
              const count = open[s] ?? 0;
              const active = severity === s;
              return (
                <button
                  key={s}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onSeverity(active ? '' : s)}
                  className={cn(
                    'flex flex-1 items-baseline justify-between gap-1 rounded-[var(--radius-control)] border px-1.5 py-0.5 text-left transition-colors duration-(--duration-fast) ease-(--ease-out)',
                    active
                      ? 'border-line-strong bg-raised'
                      : 'border-transparent hover:border-line hover:bg-raised/60',
                  )}
                >
                  <span className={cn('text-2xs font-medium', SEVERITY_TEXT[s])}>{s}</span>
                  <span className={cn('mono text-md', count ? 'text-ink' : 'text-subtle')}>
                    {count}
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      <Tile label="Postmortems owed" hint="Resolved SEV1 and SEV2 incidents with no postmortem">
        {isPending ? (
          <Skeleton className="h-5 w-10" />
        ) : (
          <Figure muted={!data.awaitingPostmortem}>{data.awaitingPostmortem}</Figure>
        )}
      </Tile>

      <Tile label="MTTA" hint="Mean time from opened to acknowledged">
        {isPending ? (
          <Skeleton className="h-5 w-16" />
        ) : (
          <Figure>{formatDuration(data.mttaMs)}</Figure>
        )}
      </Tile>

      <Tile label="MTTR" hint="Mean time from opened to resolved">
        {isPending ? (
          <Skeleton className="h-5 w-16" />
        ) : (
          <Figure>{formatDuration(data.mttrMs)}</Figure>
        )}
      </Tile>

      {/* DESIGN.md §4 asks for the AI-assisted share here. /api/stats does not count
          Firebreak-assisted incidents yet; the field lands with the agent run summary
          in Session 8, and showing an invented percentage until then would be worse
          than showing nothing. */}
      <Tile
        label="AI-assisted"
        hint="Needs a counter in /api/stats; arrives with the agent run summary"
      >
        <span className="text-xs text-subtle">Not measured yet</span>
      </Tile>
    </div>
  );
}
