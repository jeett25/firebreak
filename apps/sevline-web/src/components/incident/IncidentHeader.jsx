import { ArrowLeft } from 'lucide-react';
import { Link } from 'react-router';
import { formatDuration, formatDateTimeLong, formatUtc } from '../../lib/format.js';
import { AiStatusLabel, SeverityBadge, StatusLabel } from '../../ui/Badge.jsx';
import { Tooltip } from '../../ui/Tooltip.jsx';
import { StatusStrip } from '../StatusStrip.jsx';
import { useNow } from './useNow.js';

/**
 * The incident's identity and its clock. Everything here answers "what is this and how
 * long has it been going", which is what someone arriving mid-incident needs first.
 */
export function IncidentHeader({ incident, timeline, actions }) {
  const now = useNow();
  const opened = new Date(incident.createdAt).getTime();
  const ended = incident.resolvedAt ? new Date(incident.resolvedAt).getTime() : null;

  return (
    <header className="mb-5">
      <Link
        to="/incidents"
        className="inline-flex items-center gap-1.5 text-sm text-muted transition-colors duration-(--duration-fast) hover:text-ink"
      >
        <ArrowLeft className="size-3.5" strokeWidth={1.5} aria-hidden />
        Incidents
      </Link>

      <div className="mt-2 flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="mono text-sm text-subtle">{incident.key}</span>
            <SeverityBadge severity={incident.severity} />
            <StatusLabel status={incident.status} />
            {incident.source === 'firebreak' && (
              <span className="meta rounded-sm border border-accent/35 px-1 py-px text-accent/80">
                Opened by Firebreak
              </span>
            )}
          </div>
          <h1 className="mt-1.5 text-xl font-semibold text-ink">{incident.title}</h1>
          {incident.services.length > 0 && (
            <p className="mono mt-1 text-sm text-muted">{incident.services.join(' · ')}</p>
          )}
        </div>
        {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
      </div>

      <dl className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
        <Stat label={ended ? 'Lasted' : 'Open for'}>
          <span className="mono text-ink">{formatDuration((ended ?? now) - opened)}</span>
        </Stat>
        <Stat label="Commander">
          <span className={incident.commander ? 'text-ink' : 'text-subtle'}>
            {incident.commander?.name ?? 'Nobody yet'}
          </span>
        </Stat>
        <Stat label="Opened">
          <Tooltip
            content={
              <span className="grid gap-0.5">
                <span>{formatDateTimeLong(incident.createdAt)}</span>
                <span className="mono text-subtle">{formatUtc(incident.createdAt)}</span>
              </span>
            }
          >
            <time
              dateTime={incident.createdAt}
              tabIndex={0}
              className="mono cursor-default text-ink"
            >
              {formatDateTimeLong(incident.createdAt)}
            </time>
          </Tooltip>
        </Stat>
        <Stat label="Firebreak">
          <AiStatusLabel status={incident.aiStatus} />
        </Stat>
      </dl>

      <div className="mt-4">
        <StatusStrip incident={incident} timeline={timeline} now={now} />
      </div>
    </header>
  );
}

const Stat = ({ label, children }) => (
  <div className="flex items-baseline gap-2">
    <dt className="meta">{label}</dt>
    <dd>{children}</dd>
  </div>
);
