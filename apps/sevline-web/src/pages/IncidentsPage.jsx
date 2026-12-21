import { SEVERITIES } from '@sevline/shared';
import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { useIncidents } from '../api/incidents.js';
import { SeverityBadge, StatusLabel } from '../components/Badges.jsx';
import { FormError } from '../components/FormError.jsx';
import { StatsBar } from '../components/StatsBar.jsx';
import { timeAgo } from '../lib/format.js';

const STATUS_FILTERS = [
  ['open', 'Open'],
  ['resolved', 'Resolved'],
  ['closed', 'Closed'],
  ['', 'All'],
];

export function IncidentsPage() {
  // Filters live in the URL so a filtered view can be shared or bookmarked.
  const [params, setParams] = useSearchParams();
  const status = params.get('status') ?? 'open';
  const severity = params.get('severity') ?? '';
  const q = params.get('q') ?? '';
  const page = Number(params.get('page') ?? 1);

  const [search, setSearch] = useState(q);
  const navigate = useNavigate();

  const update = (patch) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries({ page: '', ...patch })) {
      if (v === '' || v == null) next.delete(k);
      else next.set(k, v);
    }
    if (patch.status === '') next.set('status', '');
    setParams(next, { replace: true });
  };

  // Debounce typing so we don't hit the API on every keystroke.
  useEffect(() => {
    if (search === q) return;
    const t = setTimeout(() => update({ q: search.trim() }), 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  const { data, error, isPending, isPlaceholderData } = useIncidents({
    status: status || undefined,
    severity,
    q,
    page,
  });

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-xl font-semibold">Incidents</h1>
        <Link to="/incidents/new" className="btn-primary">
          Report incident
        </Link>
      </div>

      <StatsBar />

      <div className="mb-3 flex flex-wrap items-center gap-3">
        <div
          role="group"
          aria-label="Status"
          className="inline-flex rounded border border-line bg-surface p-0.5"
        >
          {STATUS_FILTERS.map(([value, label]) => (
            <button
              key={label}
              aria-pressed={status === value}
              onClick={() => update({ status: value })}
              className={`rounded-sm px-3 py-1 text-sm ${
                status === value ? 'bg-ink text-white' : 'text-muted hover:text-ink'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <label className="sr-only" htmlFor="severity-filter">
          Severity
        </label>
        <select
          id="severity-filter"
          className="field w-auto"
          value={severity}
          onChange={(e) => update({ severity: e.target.value })}
        >
          <option value="">Any severity</option>
          {SEVERITIES.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
        <label className="sr-only" htmlFor="search">
          Search
        </label>
        <input
          id="search"
          type="search"
          className="field w-64"
          placeholder="Search title or INC-12"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      <FormError error={error} />

      <div className={`panel overflow-x-auto ${isPlaceholderData ? 'opacity-60' : ''}`}>
        <table className="w-full text-sm">
          <thead className="border-b border-line text-left text-muted">
            <tr>
              <th className="px-3 py-2 font-medium">Incident</th>
              <th className="px-3 py-2 font-medium">Status</th>
              <th className="px-3 py-2 font-medium">Services</th>
              <th className="px-3 py-2 font-medium">Commander</th>
              <th className="px-3 py-2 text-right font-medium">Opened</th>
            </tr>
          </thead>
          <tbody>
            {isPending && (
              <tr>
                <td colSpan={5} className="px-3 py-8 text-center text-muted">
                  Loading incidents…
                </td>
              </tr>
            )}
            {data?.items.length === 0 && (
              <tr>
                <td colSpan={5} className="px-3 py-10 text-center text-muted">
                  {status === 'open' && !q && !severity
                    ? 'No open incidents. If something breaks, report it here.'
                    : 'No incidents match these filters.'}
                </td>
              </tr>
            )}
            {data?.items.map((inc) => (
              <tr
                key={inc.id}
                onClick={() => navigate(`/incidents/${inc.id}`)}
                className="cursor-pointer border-b border-line last:border-b-0 hover:bg-canvas/60"
              >
                <td className="px-3 py-2.5">
                  <div className="flex items-center gap-2">
                    <SeverityBadge severity={inc.severity} />
                    <span className="text-muted">{inc.key}</span>
                  </div>
                  <Link
                    to={`/incidents/${inc.id}`}
                    className="mt-0.5 block font-medium hover:underline"
                    onClick={(e) => e.stopPropagation()}
                  >
                    {inc.title}
                  </Link>
                </td>
                <td className="px-3 py-2.5 whitespace-nowrap">
                  <StatusLabel status={inc.status} />
                </td>
                <td className="px-3 py-2.5 text-muted">{inc.services.join(', ')}</td>
                <td className="px-3 py-2.5 whitespace-nowrap">
                  {inc.commander?.name ?? <span className="text-sev2">Unassigned</span>}
                </td>
                <td className="px-3 py-2.5 text-right whitespace-nowrap text-muted">
                  {timeAgo(inc.createdAt)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {data && data.pages > 1 && (
        <div className="mt-3 flex items-center justify-end gap-2 text-sm">
          <span className="text-muted">
            Page {data.page} of {data.pages}
          </span>
          <button
            className="btn-secondary"
            disabled={page <= 1}
            onClick={() => update({ page: page - 1 })}
          >
            Previous
          </button>
          <button
            className="btn-secondary"
            disabled={page >= data.pages}
            onClick={() => update({ page: page + 1 })}
          >
            Next
          </button>
        </div>
      )}
    </div>
  );
}
