import { useMemo, useRef } from 'react';
import { useSearchParams } from 'react-router';
import { useIncidents } from '../api/incidents.js';
import { ActionLink } from '../components/incidents/ActionLink.jsx';
import { IncidentFilters } from '../components/incidents/IncidentFilters.jsx';
import { INCIDENT_COLUMN_COUNT, IncidentsTable } from '../components/incidents/IncidentsTable.jsx';
import { InlineError } from '../components/incidents/InlineError.jsx';
import { Pagination } from '../components/incidents/Pagination.jsx';
import { useRowCursor } from '../components/incidents/useRowCursor.js';
import { StatsBar } from '../components/StatsBar.jsx';
import { useHotkeys } from '../shell/useHotkeys.js';
import { Button, EmptyState, Kbd } from '../ui/index.js';

const PAGE_SIZE = 25;

// A row is 37px tall. Short last pages are padded to this height so paging back and
// forth doesn't make the whole page jump (DESIGN.md §6).
const ROW_HEIGHT = 37;

export function IncidentsPage() {
  // The filters are the URL. A filtered list is then a link someone can paste into the
  // incident channel, and the back button walks the filters the way it should.
  const [params, setParams] = useSearchParams();
  const status = params.get('status') ?? 'open';
  const severity = params.get('severity') ?? 'any';
  const q = params.get('q') ?? '';
  const page = Math.max(1, Number(params.get('page') ?? 1) || 1);

  const searchRef = useRef(null);

  const update = (patch) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(patch)) {
      // 'open' and 'any' are the defaults, so they stay out of the URL and a plain
      // /incidents link is the same view as the one the buttons produce.
      if (!value || value === 'any' || (key === 'status' && value === 'open')) next.delete(key);
      else next.set(key, String(value));
    }
    if (!('page' in patch)) next.delete('page');
    setParams(next, { replace: !('page' in patch) });
  };

  const { data, error, isPending, isFetching, isPlaceholderData, refetch } = useIncidents({
    // 'all' is the UI's word for "no status filter"; the API only knows the five
    // statuses plus 'open', so it never sees it.
    status: status === 'all' ? undefined : status,
    severity: severity === 'any' ? '' : severity,
    q,
    page,
    limit: PAGE_SIZE,
  });

  const items = data?.items ?? [];
  const { cursorId, setCursorId, rowRefs, move } = useRowCursor(items);

  const hotkeys = useMemo(
    () => ({
      j: () => move(1),
      k: () => move(-1),
      '/': () => searchRef.current?.focus(),
    }),
    [move],
  );
  // useHotkeys ignores plain-letter keys while the caret is in an input, so j, k and /
  // stay literal characters inside the search box. Enter is deliberately absent: the
  // cursor holds focus on the row's link, so the browser already opens it.
  useHotkeys(hotkeys);

  const filtered = status !== 'open' || severity !== 'any' || q !== '';
  const filler = data && data.pages > 1 ? PAGE_SIZE - items.length : 0;

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-baseline gap-3">
          <h1 className="text-xl font-semibold tracking-tight">Incidents</h1>
          {/* Fixed-height, absolutely nothing moving: a refetch should be noticeable
              only to someone looking for it. */}
          <span aria-live="polite" className="mono h-4 text-xs text-subtle">
            {isFetching && !isPending ? 'Updating…' : ''}
          </span>
        </div>
        <div className="flex items-center gap-3">
          <span className="hidden items-center gap-1 text-xs text-subtle md:flex">
            <Kbd>j</Kbd>
            <Kbd>k</Kbd>
            move
            <Kbd className="ml-1">↵</Kbd>
            open
          </span>
          <ActionLink to="/incidents/new">Report incident</ActionLink>
        </div>
      </div>

      <StatsBar
        severity={severity === 'any' ? '' : severity}
        onSeverity={(s) => update({ severity: s })}
      />

      <IncidentFilters
        status={status}
        severity={severity}
        q={q}
        searchRef={searchRef}
        filtered={filtered}
        onChange={update}
        onClear={() => setParams(new URLSearchParams(), { replace: true })}
      />

      {error && <InlineError error={error} onRetry={refetch} className="mb-3" />}

      <IncidentsTable
        items={items}
        loading={isPending}
        stale={isPlaceholderData}
        cursorId={cursorId}
        onCursor={setCursorId}
        rowRefs={rowRefs}
      >
        {!isPending && items.length === 0 && !error && (
          <tr>
            <td colSpan={INCIDENT_COLUMN_COUNT}>
              {filtered ? (
                <EmptyState
                  title="No incidents match these filters."
                  action={
                    <Button
                      variant="secondary"
                      onClick={() => setParams(new URLSearchParams(), { replace: true })}
                    >
                      Clear filters
                    </Button>
                  }
                />
              ) : (
                <EmptyState
                  title="No open incidents."
                  hint="When something breaks, report it here — or let Firebreak open it from an alert."
                  action={<ActionLink to="/incidents/new">Report incident</ActionLink>}
                />
              )}
            </td>
          </tr>
        )}
        {filler > 0 && (
          <tr aria-hidden style={{ height: filler * ROW_HEIGHT }}>
            <td colSpan={INCIDENT_COLUMN_COUNT} />
          </tr>
        )}
      </IncidentsTable>

      {data && data.pages > 1 && (
        <Pagination
          page={data.page}
          pages={data.pages}
          total={data.total}
          limit={PAGE_SIZE}
          onPage={(next) => update({ page: next })}
        />
      )}
    </div>
  );
}

export default IncidentsPage;
