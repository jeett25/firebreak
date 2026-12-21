import { SEVERITIES } from '@sevline/shared';
import { useStats } from '../api/incidents.js';
import { formatDuration } from '../lib/format.js';
import { SeverityBadge } from './Badges.jsx';
import { FormError } from './FormError.jsx';

function Group({ label, children }) {
  return (
    <div className="flex items-center gap-2">
      <span className="text-muted">{label}</span>
      {children}
    </div>
  );
}

// One compact row of the numbers an on-call person checks first: what is open
// right now, what work is outstanding, and how we have been doing lately.
export function StatsBar() {
  const { data, error, isPending } = useStats();

  if (error) return <FormError error={error} />;

  if (isPending) {
    return (
      <div className="panel mb-3 px-3 py-2 text-sm text-muted" aria-busy="true">
        Loading stats…
      </div>
    );
  }

  const open = data.openBySeverity ?? {};

  return (
    <div className="panel mb-3 flex flex-wrap items-center gap-x-6 gap-y-2 px-3 py-2 text-sm">
      <Group label="Open">
        {SEVERITIES.map((s) => (
          <span key={s} className="flex items-center gap-1">
            <SeverityBadge severity={s} />
            <span className={open[s] ? 'font-medium' : 'text-muted'}>{open[s] ?? 0}</span>
          </span>
        ))}
      </Group>

      <Group label="Awaiting postmortem">
        <span className={data.awaitingPostmortem ? 'font-medium' : 'text-muted'}>
          {data.awaitingPostmortem}
        </span>
      </Group>

      <Group label="Average time to acknowledge">
        <span className="font-medium">{formatDuration(data.mttaMs)}</span>
      </Group>

      <Group label="to resolve">
        <span className="font-medium">{formatDuration(data.mttrMs)}</span>
      </Group>

      <span className="text-xs text-muted sm:ml-auto">Last {data.windowDays} days</span>
    </div>
  );
}
