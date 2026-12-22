import { Link } from 'react-router';
import cn from 'clsx';
import {
  AiStatusLabel,
  SeverityBadge,
  Skeleton,
  StatusLabel,
  Table,
  Tbody,
  Td,
  Th,
  Thead,
  Tr,
} from '../../ui/index.js';
import { Commander, RelativeTime, ServiceList } from './cells.jsx';

/**
 * One description of the columns, used by the header, the rows and the skeleton. The
 * widths are fixed here so loading, loaded and empty states are all exactly the same
 * size, and so narrow screens drop whole columns instead of squeezing every one of
 * them into unreadability.
 */
const COLUMNS = [
  { key: 'key', label: 'Incident', className: 'w-[82px]', skeleton: '70%' },
  { key: 'title', label: 'Title', skeleton: '85%' },
  { key: 'severity', label: 'Sev', className: 'w-[62px]', skeleton: '80%' },
  { key: 'status', label: 'Status', className: 'hidden w-[128px] sm:table-cell', skeleton: '75%' },
  {
    key: 'services',
    label: 'Services',
    className: 'hidden w-[180px] lg:table-cell',
    skeleton: '80%',
  },
  {
    key: 'commander',
    label: 'Commander',
    className: 'hidden w-[140px] lg:table-cell',
    skeleton: '65%',
  },
  { key: 'age', label: 'Age', align: 'right', className: 'w-[76px]', skeleton: '60%' },
  {
    key: 'ai',
    label: 'Firebreak',
    className: 'hidden w-[142px] md:table-cell',
    skeleton: '70%',
  },
];

export const INCIDENT_COLUMN_COUNT = COLUMNS.length;

// Declared in the row's own style, which is what keeps it honest: a CSS animation runs
// when the element mounts, so rows slide in on the first load and when a new incident
// appears, and sit still through every re-render in between. The stagger is capped so a
// long page is fully settled inside ~200ms.
const ROW_ENTRANCE = 'slide-up-in var(--duration-base) var(--ease-out) backwards';

// The delay has to be asked about in JS rather than left to the global reduced-motion
// rule: that rule shortens durations, and a row held at `backwards` through a delay it
// cannot see would simply be missing for 200ms.
const rowDelay = (index) =>
  globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    ? '0ms'
    : `${Math.min(index, 10) * 18}ms`;

export function IncidentsTable({ items, loading, stale, cursorId, onCursor, rowRefs, children }) {
  return (
    <Table
      className={cn(
        'table-fixed transition-opacity duration-(--duration-base)',
        stale && 'opacity-60',
      )}
    >
      <Thead>
        <tr>
          {COLUMNS.map((col) => (
            <Th key={col.key} align={col.align} className={col.className}>
              {col.label}
            </Th>
          ))}
        </tr>
      </Thead>
      <Tbody>
        {loading
          ? Array.from({ length: 8 }, (_, row) => (
              <tr key={row} className="border-b border-line/70 last:border-0">
                {COLUMNS.map((col) => (
                  <td key={col.key} className={cn('px-3 py-2', col.className)}>
                    <Skeleton className="h-3.5" style={{ width: col.skeleton }} />
                  </td>
                ))}
              </tr>
            ))
          : items.map((incident, index) => (
              <IncidentRow
                key={incident.id}
                incident={incident}
                index={index}
                selected={incident.id === cursorId}
                onCursor={onCursor}
                rowRefs={rowRefs}
              />
            ))}
        {children}
      </Tbody>
    </Table>
  );
}

function IncidentRow({ incident, index, selected, onCursor, rowRefs }) {
  return (
    <Tr
      interactive
      selected={selected}
      style={{ animation: ROW_ENTRANCE, animationDelay: rowDelay(index) }}
      // The row is a convenience target for the mouse; the link in the first cell is
      // what makes it reachable, and focusing it is what moves the j/k cursor.
      onClick={(event) => {
        if (event.target.closest('a,button,[tabindex]')) return;
        rowRefs.current.get(incident.id)?.querySelector('a')?.click();
      }}
      onFocusCapture={() => onCursor(incident.id)}
      ref={(node) => {
        const map = rowRefs.current;
        if (node) map.set(incident.id, node);
        else map.delete(incident.id);
      }}
    >
      <Td>
        <Link
          to={`/incidents/${incident.id}`}
          className="mono rounded-sm text-xs text-muted hover:text-ink"
          // The link carries the title for screen readers: "INC-12" alone says nothing
          // about which incident this row is.
          aria-label={`${incident.key} ${incident.title}`}
        >
          {incident.key}
        </Link>
      </Td>
      <Td className="max-w-0">
        <span className="block truncate font-medium text-ink" title={incident.title}>
          {incident.title}
        </span>
      </Td>
      <Td>
        <SeverityBadge severity={incident.severity} />
      </Td>
      <Td className="hidden sm:table-cell">
        <StatusLabel status={incident.status} />
      </Td>
      <Td className="hidden max-w-0 lg:table-cell">
        <ServiceList services={incident.services} />
      </Td>
      <Td className="hidden max-w-0 lg:table-cell">
        <Commander user={incident.commander} />
      </Td>
      <Td align="right">
        <RelativeTime date={incident.createdAt} className="mono rounded-sm text-xs text-muted" />
      </Td>
      <Td className="hidden md:table-cell">
        <AiStatusLabel status={incident.aiStatus} />
      </Td>
    </Tr>
  );
}
