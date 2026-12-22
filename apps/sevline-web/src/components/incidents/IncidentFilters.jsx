import { SEVERITIES } from '@sevline/shared/incident.js';
import { Search, X } from 'lucide-react';
import { useEffect, useRef } from 'react';
import cn from 'clsx';
import { STATUS_LABEL } from '../../lib/format.js';
import { Button, Kbd, Select } from '../../ui/index.js';

const STATUS_TABS = [
  ['open', 'Open'],
  ['resolved', STATUS_LABEL.resolved],
  ['closed', STATUS_LABEL.closed],
  ['all', 'All'],
];

const SEVERITY_OPTIONS = [
  { value: 'any', label: 'Any severity' },
  ...SEVERITIES.map((s) => ({ value: s, label: s })),
];

export function IncidentFilters({ status, severity, q, onChange, searchRef, filtered, onClear }) {
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2">
      <div
        role="group"
        aria-label="Status"
        className="inline-flex rounded-[var(--radius-control)] border border-line bg-sunken p-0.5"
      >
        {STATUS_TABS.map(([value, label]) => {
          const active = status === value;
          return (
            <button
              key={value}
              type="button"
              aria-pressed={active}
              onClick={() => onChange({ status: value })}
              className={cn(
                'rounded-[4px] px-2.5 py-1 text-sm transition-colors duration-(--duration-fast) ease-(--ease-out)',
                active
                  ? 'bg-raised font-medium text-ink shadow-[inset_0_0_0_1px_var(--c-line-strong)]'
                  : 'text-muted hover:text-ink',
              )}
            >
              {label}
            </button>
          );
        })}
      </div>

      <Select
        label="Severity"
        value={severity}
        onValueChange={(value) => onChange({ severity: value })}
        options={SEVERITY_OPTIONS}
      />

      <SearchBox inputRef={searchRef} value={q} onCommit={(value) => onChange({ q: value })} />

      {filtered && (
        <Button variant="ghost" size="sm" onClick={onClear}>
          <X className="size-3.5" strokeWidth={1.5} aria-hidden />
          Clear filters
        </Button>
      )}
    </div>
  );
}

/**
 * Uncontrolled on purpose. The URL is the source of truth for the query, but writing
 * every keystroke into it would push a history entry per letter, so typing is
 * debounced; keeping the DOM node authoritative in between is what lets the caret and
 * focus survive the commit. The effect pushes the URL back into the field when it
 * changes from somewhere else — the back button, or a cleared filter.
 */
function SearchBox({ inputRef, value, onCommit }) {
  const timer = useRef(null);

  useEffect(() => {
    const el = inputRef.current;
    if (el && el.value !== value) el.value = value;
  }, [value, inputRef]);

  useEffect(() => () => clearTimeout(timer.current), []);

  return (
    <div className="relative">
      <Search
        className="pointer-events-none absolute top-1/2 left-2 size-3.5 -translate-y-1/2 text-subtle"
        strokeWidth={1.5}
        aria-hidden
      />
      <input
        ref={inputRef}
        type="search"
        aria-label="Search incidents"
        defaultValue={value}
        placeholder="Search title or INC-12"
        onChange={(event) => {
          const next = event.target.value.trim();
          clearTimeout(timer.current);
          timer.current = setTimeout(() => onCommit(next), 300);
        }}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            clearTimeout(timer.current);
            onCommit(event.currentTarget.value.trim());
          }
          if (event.key === 'Escape') event.currentTarget.blur();
        }}
        className="h-7 w-56 rounded-[var(--radius-control)] border border-line bg-sunken pr-8 pl-7 text-sm text-ink transition-colors duration-(--duration-fast) ease-(--ease-out) placeholder:text-subtle hover:border-line-strong focus:border-accent focus:outline-none"
      />
      <Kbd className="absolute top-1/2 right-1.5 -translate-y-1/2">/</Kbd>
    </div>
  );
}
