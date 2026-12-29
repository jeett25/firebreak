import { formatMs } from './agentMeta.js';

const compact = (n) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));

/**
 * The budget is not trivia: a run that hits the cost cap escalates with partial findings
 * (PROJECT.md §8.3), so "how close did it get" is part of reading whether the conclusion
 * is complete. The bar is tinted by headroom, not by brand.
 */
function capTone(fraction) {
  if (fraction >= 0.85) return 'bg-sev2';
  if (fraction >= 0.6) return 'bg-st-identified';
  return 'bg-line-strong';
}

function Stat({ label, value, title }) {
  return (
    <div title={title}>
      <dt className="meta">{label}</dt>
      <dd className="mono text-sm text-ink">{value}</dd>
    </div>
  );
}

export function CostMeter({ cost }) {
  const fraction = cost.capUsd ? Math.min(cost.usd / cost.capUsd, 1) : 0;
  return (
    <section
      aria-label="Cost and time"
      className="space-y-2 rounded-[var(--radius-control)] border border-line bg-sunken/60 p-2.5"
    >
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Stat label="tokens in" value={compact(cost.tokensIn)} title={`${cost.tokensIn} tokens`} />
        <Stat
          label="tokens out"
          value={compact(cost.tokensOut)}
          title={`${cost.tokensOut} tokens`}
        />
        <Stat label="tool calls" value={cost.toolCalls} />
        <Stat label="wall clock" value={formatMs(cost.wallMs)} />
      </dl>
      <div>
        <div className="flex items-baseline justify-between gap-2">
          <span className="meta">cost</span>
          <span className="mono text-2xs text-muted">
            <span className="text-ink">${cost.usd.toFixed(3)}</span> of ${cost.capUsd?.toFixed(2)}{' '}
            cap · {Math.round(fraction * 100)}%
          </span>
        </div>
        <div className="mt-1 h-1 overflow-hidden rounded-sm bg-canvas" aria-hidden>
          <div
            className={`h-full rounded-sm ${capTone(fraction)} transition-[width] duration-(--duration-base) ease-(--ease-out)`}
            style={{ width: `${Math.max(fraction * 100, 1)}%` }}
          />
        </div>
      </div>
    </section>
  );
}
