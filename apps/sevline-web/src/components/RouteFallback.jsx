import { Skeleton } from '../ui/Skeleton.jsx';

/**
 * Shown while a route chunk loads. Skeletons shaped roughly like a page header and a
 * table, never a full-page spinner (DESIGN.md §5), so the switch between routes does
 * not flash an empty screen.
 */
export function RouteFallback() {
  return (
    <div className="grid gap-4 px-5 py-5" role="status" aria-label="Loading">
      <Skeleton className="h-6 w-48" />
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} className="h-16" />
        ))}
      </div>
      <Skeleton className="h-64" />
    </div>
  );
}
