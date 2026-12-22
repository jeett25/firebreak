import { AlertTriangle } from 'lucide-react';
import cn from 'clsx';
import { Button } from '../../ui/index.js';

/**
 * Inline, specific, recoverable (DESIGN.md §5). The server's error code is shown next
 * to the message because it is the one string worth pasting into a bug report, and a
 * failed list is never a dead end: retry is right there.
 */
export function InlineError({ error, onRetry, className }) {
  if (!error) return null;
  return (
    <div
      role="alert"
      className={cn(
        'flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[var(--radius-panel)] border border-sev1/40 bg-sev1/5 px-3 py-2 text-sm',
        className,
      )}
    >
      <AlertTriangle className="size-4 shrink-0 text-sev1" strokeWidth={1.5} aria-hidden />
      <span className="text-ink">{error.message}</span>
      {error.code && error.code !== 'UNKNOWN' && (
        <span className="mono text-2xs text-subtle">{error.code}</span>
      )}
      {onRetry && (
        <Button variant="secondary" size="xs" className="ml-auto" onClick={() => onRetry()}>
          Retry
        </Button>
      )}
    </div>
  );
}
