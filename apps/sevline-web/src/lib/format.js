const MIN = 60_000;
const HOUR = 60 * MIN;
const DAY = 24 * HOUR;

export function formatDuration(ms) {
  if (ms == null) return '–';
  if (ms < MIN) return '<1m';
  if (ms < HOUR) return `${Math.round(ms / MIN)}m`;
  if (ms < DAY) {
    const h = Math.floor(ms / HOUR);
    const m = Math.round((ms % HOUR) / MIN);
    return m ? `${h}h ${m}m` : `${h}h`;
  }
  const d = Math.floor(ms / DAY);
  const h = Math.round((ms % DAY) / HOUR);
  return h ? `${d}d ${h}h` : `${d}d`;
}

export const timeAgo = (date) => {
  const ms = Date.now() - new Date(date).getTime();
  return ms < MIN ? 'just now' : `${formatDuration(ms)} ago`;
};

export const formatDateTime = (date) =>
  new Date(date).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });

export const STATUS_LABEL = {
  investigating: 'Investigating',
  identified: 'Identified',
  monitoring: 'Monitoring',
  resolved: 'Resolved',
  closed: 'Closed',
};

// The long form for tooltips: the viewer's zone and UTC both spelled out, because at
// 2am "14:03" is ambiguous and the engineer on the other end of the call is elsewhere.
export const formatDateTimeLong = (date) =>
  new Date(date).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'medium' });

export const formatUtc = (date) =>
  `${new Date(date).toISOString().slice(0, 19).replace('T', ' ')} UTC`;
