import { formatDateTime, formatDuration } from '../../lib/format.js';

/**
 * The facts that are worth keeping on screen but are nobody's first question: who
 * reported it, the alert that opened it, and the derived times. A rail rather than a
 * header row, so the timeline keeps the width (DESIGN.md §4).
 */
export function DetailsRail({ incident }) {
  const opened = new Date(incident.createdAt).getTime();
  const rows = [
    ['Reported by', incident.reportedBy?.name],
    ['Source', incident.source === 'firebreak' ? 'Alert via Firebreak' : 'Reported by a person'],
    [
      'Time to acknowledge',
      incident.acknowledgedAt && formatDuration(new Date(incident.acknowledgedAt) - opened),
    ],
    [
      'Time to resolve',
      incident.resolvedAt && formatDuration(new Date(incident.resolvedAt) - opened),
    ],
    ['Closed', incident.closedAt && formatDateTime(incident.closedAt)],
    // The fingerprint is what makes the create idempotent, so it is the key that ties
    // this incident back to the alert in Alertmanager.
    ['Alert fingerprint', incident.alertFingerprint],
  ].filter(([, value]) => value);

  return (
    <dl className="panel divide-y divide-line text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="grid gap-0.5 px-3 py-2">
          <dt className="meta">{label}</dt>
          <dd
            className={
              label === 'Alert fingerprint' ? 'mono text-xs break-all text-muted' : 'text-ink'
            }
          >
            {value}
          </dd>
        </div>
      ))}
    </dl>
  );
}
