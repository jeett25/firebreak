import { formatDateTimeLong, formatUtc, timeAgo } from '../../lib/format.js';
import { Tooltip } from '../../ui/index.js';

/**
 * Relative in the row, absolute in the tooltip. The relative form is what someone
 * scanning the list actually compares; the exact local time and UTC are what they
 * paste into a call (DESIGN.md §5).
 */
export function RelativeTime({ date, className }) {
  return (
    <Tooltip
      content={
        <span className="block font-mono text-2xs leading-relaxed">
          {formatDateTimeLong(date)}
          <br />
          {formatUtc(date)}
        </span>
      }
    >
      <time dateTime={new Date(date).toISOString()} tabIndex={0} className={className}>
        {timeAgo(date)}
      </time>
    </Tooltip>
  );
}

/**
 * Services, capped at two plus a `+n`. A row must stay one line high whatever the
 * service list looks like, so the overflow goes into a tooltip that is reachable by
 * keyboard as well as by pointer.
 */
export function ServiceList({ services }) {
  if (!services?.length) return <span className="text-subtle">–</span>;
  const shown = services.slice(0, 2);
  const rest = services.slice(2);
  return (
    <span className="flex min-w-0 items-center gap-1.5">
      <span className="min-w-0 truncate text-muted">{shown.join(', ')}</span>
      {rest.length > 0 && (
        <Tooltip content={rest.join(', ')}>
          <span
            tabIndex={0}
            className="mono shrink-0 rounded-sm border border-line px-1 text-2xs text-subtle"
          >
            +{rest.length}
          </span>
        </Tooltip>
      )}
    </span>
  );
}

// An unassigned commander is a fact, not an alarm: the thing that escalates an
// incident is its severity, so this stays as quiet as any other missing value.
export const Commander = ({ user }) =>
  user ? (
    <span className="truncate text-muted">{user.name}</span>
  ) : (
    <span className="text-subtle">—</span>
  );
