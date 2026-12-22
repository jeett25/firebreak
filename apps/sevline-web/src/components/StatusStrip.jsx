import { STATUS_LABEL, formatDuration } from '../lib/format.js';
import { STATUS_DOT } from '../ui/Badge.jsx';

// Rebuilds how long the incident spent in each status from its timeline and
// draws it as one proportional bar. Segments of the same status are summed in
// the legend (an incident can go back to investigating more than once).
export function buildSegments(incident, timeline, now) {
  const segments = [];
  let status = 'investigating';
  let start = new Date(incident.createdAt).getTime();

  for (const event of timeline) {
    if (event.type !== 'status_changed') continue;
    const at = new Date(event.createdAt).getTime();
    segments.push({ status, ms: at - start });
    status = event.to;
    start = at;
  }
  // `now` is passed in rather than read here, so the component stays pure and the
  // ongoing segment actually grows as the clock ticks (see useNow).
  if (status !== 'closed') segments.push({ status, ms: (now ?? start) - start, ongoing: true });
  return segments.filter((s) => s.ms > 0);
}

export function StatusStrip({ incident, timeline, now }) {
  const segments = buildSegments(incident, timeline, now);
  const total = segments.reduce((sum, s) => sum + s.ms, 0) || 1;

  const totals = {};
  for (const s of segments) totals[s.status] = (totals[s.status] ?? 0) + s.ms;

  return (
    <figure>
      <div
        className="flex h-2.5 overflow-hidden rounded-sm bg-sunken"
        role="img"
        aria-label="Time spent in each status"
      >
        {segments.map((s, i) => (
          <div
            key={i}
            className={`${STATUS_DOT[s.status]} border-r border-canvas last:border-r-0`}
            style={{ width: `${Math.max((s.ms / total) * 100, 1.5)}%` }}
            title={`${STATUS_LABEL[s.status]}: ${formatDuration(s.ms)}`}
          />
        ))}
      </div>
      <figcaption className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
        {Object.entries(totals).map(([status, ms]) => (
          <span key={status} className="inline-flex items-center gap-1.5">
            <span className={`size-2 rounded-full ${STATUS_DOT[status]}`} aria-hidden />
            {STATUS_LABEL[status]} <span className="text-ink">{formatDuration(ms)}</span>
          </span>
        ))}
      </figcaption>
    </figure>
  );
}
