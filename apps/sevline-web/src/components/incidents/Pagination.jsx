import { ChevronLeft, ChevronRight } from 'lucide-react';
import { Button } from '../../ui/index.js';

export function Pagination({ page, pages, total, limit, onPage }) {
  const first = (page - 1) * limit + 1;
  const last = Math.min(page * limit, total);
  return (
    <div className="mt-3 flex items-center justify-between gap-3 text-sm">
      <p className="text-muted">
        <span className="mono text-ink">
          {first}–{last}
        </span>{' '}
        of <span className="mono text-ink">{total}</span>
      </p>
      <div className="flex items-center gap-2">
        <span className="mono text-xs text-subtle">
          {page} / {pages}
        </span>
        <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          <ChevronLeft className="size-3.5" strokeWidth={1.5} aria-hidden />
          Previous
        </Button>
        <Button
          variant="secondary"
          size="sm"
          disabled={page >= pages}
          onClick={() => onPage(page + 1)}
        >
          Next
          <ChevronRight className="size-3.5" strokeWidth={1.5} aria-hidden />
        </Button>
      </div>
    </div>
  );
}
