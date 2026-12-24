const MIN = 60_000;
const HOUR = 60 * MIN;
const DAY = 24 * HOUR;

export function formatDuration(ms) {
  if (ms == null) return '–';
  if (ms < MIN) return '<1m';
  if (ms < HOUR) return `${Math.round(ms / MIN)}m`;
  if (ms < DAY) {
    // Carry, or rounding produces "10h 60m" -- which it did, on screen, for ten hours.
    const h = Math.floor(ms / HOUR);
    const m = Math.round((ms % HOUR) / MIN);
    // 23h 59.8m carries twice: to 24h, and from there into the day branch below.
    if (m < 60) return m ? `${h}h ${m}m` : `${h}h`;
    if (h < 23) return `${h + 1}h`;
  }
  let d = Math.floor(ms / DAY);
  let h = Math.round((ms % DAY) / HOUR);
  if (h === 24) {
    d += 1;
    h = 0;
  }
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

/**
 * Seconds and minutes, for things that take seconds: a tool call, a step, a whole run.
 * `formatDuration` starts at "<1m", which is true and useless when the number you care
 * about is 3.3 seconds.
 */
export function formatElapsed(ms) {
  if (ms == null) return '–';
  if (ms < 1000) return `${Math.round(ms)}ms`;
  if (ms < 59_500) return `${(ms / 1000).toFixed(ms < 10_000 ? 1 : 0)}s`;
  const m = Math.floor(ms / MIN);
  const s = Math.round((ms % MIN) / 1000);
  if (s === 60) return `${m + 1}m`;
  return s ? `${m}m ${s}s` : `${m}m`;
}

/** "3:23 AM" in the reader's zone -- the clock they would glance at. */
export const formatClock = (date) =>
  new Date(date).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });

/** With seconds, for correlating against a metric or a log line. */
export const formatClockSeconds = (date) =>
  new Date(date).toLocaleTimeString(undefined, {
    hour: 'numeric',
    minute: '2-digit',
    second: '2-digit',
  });

/**
 * The tooltip body for any timestamp: the reader's zone and UTC, both spelled out.
 * At 2am "14:03" is ambiguous, and the person on the other end of the call is elsewhere.
 */
export const timeTooltip = (date) => `${formatDateTimeLong(date)}\n${formatUtc(date)}`;

/**
 * A fresh matcher for ISO-8601 instants inside prose. Agent findings quote timestamps from
 * the telemetry they read, so their text is full of `2026-12-23T21:49:01Z` -- correct, and
 * unreadable at a glance. Anchored on the T so it cannot swallow a bare date.
 *
 * A function, not a shared constant: a global regex carries `lastIndex` between calls, so
 * one shared instance silently skips matches on every other use.
 */
export const isoMatcher = () =>
  /\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})/g;

/**
 * "Today" / "Yesterday" / "Mon, Dec 22" -- the heading a timeline groups a day's events
 * under. Compared on local calendar days, not on a 24-hour offset: an event at 11pm
 * yesterday is "Yesterday" at 1am, not "2h ago, also yesterday".
 */
export function formatDayLabel(date) {
  const d = new Date(date);
  const today = new Date();
  const startOf = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((startOf(today) - startOf(d)) / DAY);
  if (days === 0) return 'Today';
  if (days === 1) return 'Yesterday';
  return d.toLocaleDateString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: d.getFullYear() === today.getFullYear() ? undefined : 'numeric',
  });
}

/** The local calendar day an instant falls on, as a key to group by. */
export const dayKey = (date) => {
  const d = new Date(date);
  return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
};
