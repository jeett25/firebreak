import cn from 'clsx';
import { STATUS_LABEL } from '../lib/format.js';

export function Badge({ tone = 'neutral', className, children, ...props }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-sm border px-1.5 py-px text-xs font-medium whitespace-nowrap',
        tone === 'neutral' && 'border-line-strong text-muted',
        className,
      )}
      {...props}
    >
      {children}
    </span>
  );
}

// Filled for SEV1/SEV2 (someone is being paged now), outlined for SEV3/SEV4. The text
// is always the severity name, so the colour is reinforcement and never the only signal.
const SEVERITY_STYLE = {
  SEV1: 'border-sev1 bg-sev1 text-[#190309] font-semibold',
  SEV2: 'border-sev2 bg-sev2 text-[#1c0f00] font-semibold',
  SEV3: 'border-sev3/60 text-sev3',
  SEV4: 'border-sev4/60 text-sev4',
};

export function SeverityBadge({ severity, className }) {
  return (
    <span
      className={cn(
        'inline-block rounded-sm border px-1.5 py-px text-xs tracking-wide',
        SEVERITY_STYLE[severity],
        className,
      )}
    >
      {severity}
    </span>
  );
}

export const STATUS_DOT = {
  investigating: 'bg-st-investigating',
  identified: 'bg-st-identified',
  monitoring: 'bg-st-monitoring',
  resolved: 'bg-st-resolved',
  closed: 'bg-st-closed',
};

export function StatusLabel({ status, className }) {
  return (
    <span className={cn('inline-flex items-center gap-1.5 text-sm text-ink', className)}>
      <span className={cn('size-1.5 shrink-0 rounded-full', STATUS_DOT[status])} aria-hidden />
      {STATUS_LABEL[status]}
    </span>
  );
}

const TIER_STYLE = {
  0: 'border-tier0/60 text-tier0',
  1: 'border-tier1/60 text-tier1',
  2: 'border-tier2 bg-tier2/15 text-tier2 font-semibold',
};

// Tier 2 is the one that stops the run and waits for a person, so it is the loudest.
export function TierBadge({ tier, className }) {
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-sm border px-1.5 py-px text-xs',
        TIER_STYLE[tier],
        className,
      )}
      title={['Read-only', 'Low risk: runs automatically', 'Risky: needs approval'][tier]}
    >
      Tier {tier}
    </span>
  );
}

const AI_STATUS = {
  idle: { label: 'Idle', tone: 'text-subtle' },
  investigating: { label: 'Investigating', tone: 'text-live', live: true },
  awaiting_approval: { label: 'Awaiting approval', tone: 'text-accent' },
  executing: { label: 'Executing', tone: 'text-live', live: true },
  done: { label: 'Done', tone: 'text-st-resolved' },
  escalated: { label: 'Escalated', tone: 'text-sev2' },
  unavailable: { label: 'Unavailable', tone: 'text-subtle' },
};

/**
 * Where Firebreak's run is. `aiStatus` never implies anything about the incident's own
 * status, which only a human moves, so this is deliberately a quiet inline marker and
 * not a second status badge.
 */
export function AiStatusLabel({ status, className }) {
  const entry = AI_STATUS[status] ?? AI_STATUS.idle;
  if (status === 'idle') return <span className="text-subtle">–</span>;
  return (
    <span className={cn('inline-flex items-center gap-1.5 text-sm', entry.tone, className)}>
      {entry.live ? (
        <LiveDot />
      ) : (
        <span className="size-1.5 rounded-full bg-current/60" aria-hidden />
      )}
      {entry.label}
    </span>
  );
}

// The only looping animation in the app. It stops under prefers-reduced-motion.
export function LiveDot({ className }) {
  return (
    <span
      aria-hidden
      className={cn('size-1.5 shrink-0 rounded-full bg-live', className)}
      style={{ animation: 'live-pulse 2s var(--ease-out) infinite' }}
    />
  );
}
