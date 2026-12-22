import cn from 'clsx';

/**
 * One plain sentence and the next action. No illustration, no centred hero
 * (DESIGN.md §5) — an empty table should read as a fact, not as a feature.
 */
export function EmptyState({ title, hint, action, icon: Icon, className }) {
  return (
    <div className={cn('flex flex-col items-start gap-2 px-4 py-10', className)}>
      {Icon && <Icon className="size-4 text-subtle" strokeWidth={1.5} aria-hidden />}
      <p className="text-base text-ink">{title}</p>
      {hint && <p className="max-w-prose text-sm text-muted">{hint}</p>}
      {action && <div className="mt-1">{action}</div>}
    </div>
  );
}
