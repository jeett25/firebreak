import { Skeleton } from '../../ui/index.js';
import { agentMeta } from './agentMeta.js';

/**
 * The Commander's plan, first in the panel because it is what makes the rest readable:
 * the numbered steps are the contract the trace below is judged against, and the
 * dispatch list says up front that four specialists went out at once.
 */
export function PlanBlock({ plan, pending }) {
  if (!plan) {
    if (!pending) return null;
    // Shaped like the plan that is coming, so the trace below does not jump down when it
    // lands (DESIGN.md §5).
    return (
      <section aria-label="Plan" className="space-y-2">
        <h3 className="meta">Plan</h3>
        <Skeleton className="h-3.5 w-full" />
        <Skeleton className="h-3.5 w-4/5" />
        <div className="space-y-1.5 pt-1">
          <Skeleton className="h-3 w-3/5" />
          <Skeleton className="h-3 w-2/3" />
          <Skeleton className="h-3 w-1/2" />
        </div>
      </section>
    );
  }

  return (
    <section
      aria-label="Plan"
      className="space-y-2"
      style={{ animation: 'slide-up-in var(--duration-base) var(--ease-out)' }}
    >
      <h3 className="meta">Plan</h3>
      <p className="text-base text-ink">{plan.summary}</p>
      <ol className="space-y-1">
        {plan.steps.map((step, i) => (
          <li key={step} className="flex gap-2 text-sm text-muted">
            <span className="mono shrink-0 text-2xs text-subtle">{i + 1}</span>
            <span>{step}</span>
          </li>
        ))}
      </ol>
      {plan.dispatched?.length > 0 && (
        <p className="flex flex-wrap items-center gap-1.5 pt-0.5 text-xs text-subtle">
          <span>Dispatched in parallel:</span>
          {plan.dispatched.map((agent) => {
            const { label, icon: Icon } = agentMeta(agent);
            return (
              <span
                key={agent}
                className="inline-flex items-center gap-1 rounded-sm border border-line bg-raised px-1.5 py-px text-2xs text-muted"
              >
                <Icon className="size-3" strokeWidth={1.5} aria-hidden />
                {label}
              </span>
            );
          })}
        </p>
      )}
    </section>
  );
}
