import { Fragment } from 'react';

import {
  isoMatcher,
  formatClock,
  formatClockSeconds,
  formatDateTime,
  timeAgo,
  timeTooltip,
} from '../lib/format.js';

/**
 * Every timestamp the reader sees goes through here.
 *
 * DESIGN.md §5: relative, in the viewer's zone, with the absolute time and UTC in the
 * tooltip. The rule existed from Session 3 and the agent panels never followed it, so the
 * incident page was showing `2026-12-23T21:50:19.331051+00:00` to a human at 2am.
 *
 * `variant` picks what the glance gives you:
 *   relative - "11h ago", for anything in a stream where recency is the question
 *   clock    - "3:23 AM", when you are correlating against a graph
 *   seconds  - "3:23:19 AM", when you are correlating against a log line
 *   date     - "Dec 24, 3:23 AM", when the day matters
 * The other forms are always one hover away, so no variant loses information.
 */
export function Time({ value, variant = 'relative', className = '' }) {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return <span className={className}>{String(value)}</span>;

  const text =
    variant === 'clock'
      ? formatClock(date)
      : variant === 'seconds'
        ? formatClockSeconds(date)
        : variant === 'date'
          ? formatDateTime(date)
          : timeAgo(date);

  return (
    <time
      dateTime={date.toISOString()}
      title={timeTooltip(date)}
      className={`cursor-help decoration-dotted underline-offset-2 hover:underline ${className}`}
    >
      {text}
    </time>
  );
}

/**
 * Agent prose with its timestamps made readable.
 *
 * A finding body is written by a model quoting the telemetry it read, so it is full of
 * exact ISO instants: correct, and four unreadable tokens in the middle of a sentence.
 * This swaps each one for the reader's local clock time and keeps the exact value in the
 * tooltip -- the same contract as `Time`, applied inside a paragraph.
 *
 * Only full ISO-8601 instants are touched. Everything else in the string is passed through
 * as text, so nothing a model writes can be interpreted as markup.
 */
export function RichText({ children, className = '' }) {
  const text = typeof children === 'string' ? children : '';
  if (!text) return null;

  const parts = [];
  let last = 0;
  const re = isoMatcher();
  let match;
  while ((match = re.exec(text)) !== null) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    const date = new Date(match[0]);
    parts.push(
      Number.isNaN(date.getTime()) ? (
        match[0]
      ) : (
        <Time key={`${match.index}-${match[0]}`} value={date} variant="seconds" />
      ),
    );
    last = match.index + match[0].length;
  }
  if (last === 0) return <span className={className}>{text}</span>;
  if (last < text.length) parts.push(text.slice(last));

  return (
    <span className={className}>
      {parts.map((part, i) =>
        typeof part === 'string' ? <Fragment key={i}>{part}</Fragment> : part,
      )}
    </span>
  );
}
