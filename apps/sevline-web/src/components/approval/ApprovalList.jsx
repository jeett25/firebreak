import { PENDING_ACTION_STATUSES } from '@sevline/shared/action.js';
import { AlertTriangle, RotateCw } from 'lucide-react';
import { useIncidentActions } from '../../api/actions.js';
import { Button, EmptyState, Skeleton } from '../../ui/index.js';
import { ApprovalCard } from './ApprovalCard.jsx';

const isPendingAction = (action) => PENDING_ACTION_STATUSES.includes(action.status);

// A card-shaped placeholder, so the panel does not jump when the list lands.
function CardSkeleton() {
  return (
    <div className="panel grid gap-3 p-4">
      <Skeleton className="h-4 w-56" />
      <Skeleton className="h-3 w-40" />
      <Skeleton className="h-3 w-full" />
      <Skeleton className="h-3 w-3/4" />
    </div>
  );
}

/**
 * Every action Firebreak has proposed on one incident, the undecided ones first. A
 * decided action is not removed: who approved or rejected what, and why, is the record
 * the incident is audited from.
 */
export function ApprovalList({ incident, onEvidenceClick, className }) {
  const query = useIncidentActions(incident.id);

  if (query.isPending) {
    return (
      <div className={className}>
        <CardSkeleton />
      </div>
    );
  }

  if (query.error) {
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[var(--radius-panel)] border border-sev1/40 bg-sev1/5 px-3 py-2 text-sm"
      >
        <AlertTriangle className="size-4 shrink-0 text-sev1" strokeWidth={1.5} aria-hidden />
        <span className="text-ink">{query.error.message}</span>
        <Button
          variant="secondary"
          size="xs"
          className="ml-auto"
          onClick={() => query.refetch()}
          loading={query.isFetching}
        >
          <RotateCw className="size-3.5" strokeWidth={1.5} aria-hidden />
          Retry
        </Button>
      </div>
    );
  }

  const actions = query.data ?? [];
  if (actions.length === 0) {
    return (
      <EmptyState
        className={className}
        title="Firebreak has not proposed a fix on this incident."
        hint="A proposal appears here when an investigation reaches one, with its blast radius and undo plan."
      />
    );
  }

  const ordered = [
    ...actions.filter(isPendingAction),
    ...actions.filter((action) => !isPendingAction(action)),
  ];

  return (
    <div className={className}>
      <ul className="grid gap-3">
        {ordered.map((action) => (
          <li key={action.id}>
            <ApprovalCard action={action} incident={incident} onEvidenceClick={onEvidenceClick} />
          </li>
        ))}
      </ul>
    </div>
  );
}
