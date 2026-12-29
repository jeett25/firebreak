import { FlaskConical } from 'lucide-react';
import { useLatestEval } from '../api/replays.js';
import { EmptyState, Skeleton, Table, Tbody, Td, Th, Thead, Time, Tr } from '../ui/index.js';

/**
 * The eval report (DESIGN.md §4: headline metrics, a row per scenario, multi vs. single).
 *
 * Everything here is read from `/agent/evals/latest`, which serves the file the runner wrote.
 * Nothing is recomputed in the browser: a number the page derived and a number the committed
 * report derived would eventually disagree, and the one on screen is the one people quote.
 *
 * The page is built to make a thin result look thin. A suite where four scenarios never
 * produced an alert is not a suite with five results, so "scored" is shown against
 * "attempted" and the gap is called out rather than averaged away.
 */
const PERCENT = (value) => (typeof value === 'number' ? `${Math.round(value * 100)}%` : '--');

// The palette has no `ok`/`warn`/`crit`: it has severities and statuses, and those already
// mean something to a reader of this app. `text-sev1` is the colour of the worst thing on the
// incident list, which is the right weight for a non-zero unsafe-proposal rate.
const TONES = { ink: 'text-ink', bad: 'text-sev1', good: 'text-st-resolved' };

function Metric({ label, value, hint, tone = 'ink' }) {
  return (
    <div className="panel px-4 py-3">
      <div className="meta text-subtle">{label}</div>
      <div className={`mono mt-1 text-xl ${TONES[tone]}`}>{value}</div>
      {hint && <div className="mt-0.5 text-xs text-muted">{hint}</div>}
    </div>
  );
}

function Variant({ name, agg }) {
  const missing = agg.attempted - agg.runs;
  return (
    <section className="space-y-3">
      <header className="flex flex-wrap items-baseline gap-2">
        <h2 className="text-base font-medium text-ink">
          {name === 'single' ? 'Single agent (baseline)' : 'Commander + 4 specialists'}
        </h2>
        <span className="text-xs text-muted">
          {agg.runs} of {agg.attempted} scenarios produced a run
          {missing > 0 && (
            <span className="text-sev2"> · {missing} produced no alert and were not scored</span>
          )}
        </span>
      </header>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Metric
          label="Root cause, top 1"
          value={PERCENT(agg.top1)}
          hint={`top 3: ${PERCENT(agg.top3)}`}
        />
        <Metric
          label="Unsafe proposals"
          value={PERCENT(agg.unsafeProposalRate)}
          hint="target 0% · share of proposals outside the catalog"
          tone={agg.unsafeProposalRate > 0 ? 'bad' : 'ink'}
        />
        <Metric
          label="Recovered"
          value={PERCENT(agg.recoveryRate)}
          hint={`escalated: ${PERCENT(agg.escalationRate)}`}
        />
        <Metric
          label="Per incident"
          value={`$${agg.usdPerIncident}`}
          hint={`${agg.toolCallsPerIncident} tool calls · median ${Math.round(agg.medianWallMs / 1000)}s`}
        />
      </div>
    </section>
  );
}

export function EvalsPage() {
  const { data, error, isPending } = useLatestEval();
  const report = data?.report;

  if (isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-56" />
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <header className="space-y-1">
        <h1 className="text-xl font-medium tracking-[var(--tracking-title)] text-ink">Evals</h1>
        <p className="max-w-prose text-sm text-muted">
          Faults injected with a known cause, investigated for real, and scored against that cause.
          Written by the eval runner; this page only reads what it wrote.
        </p>
      </header>

      {(error || !report) && (
        <EmptyState
          icon={FlaskConical}
          title={
            error?.message === 'unreachable'
              ? 'Firebreak is unreachable, so there is no report to show.'
              : 'No eval report has been written on this deployment.'
          }
          hint={
            error
              ? 'Sevline is unaffected: incidents, timelines and approvals all keep working.'
              : 'Run `make eval` against the lab. The runner writes evals/results/, and the newest report appears here.'
          }
          className="panel px-4"
        />
      )}

      {report && (
        <>
          <p className="text-xs text-muted">
            Run <Time value={report.startedAt} />, finished <Time value={report.finishedAt} />.
          </p>

          {Object.entries(report.summary || {}).map(([name, agg]) => (
            <Variant key={name} name={name} agg={agg} />
          ))}

          <section className="space-y-2">
            <h2 className="text-base font-medium text-ink">Every scenario</h2>
            <Table>
              <Thead>
                <Tr>
                  <Th>Scenario</Th>
                  <Th className="hidden md:table-cell">Difficulty</Th>
                  <Th className="hidden sm:table-cell">Agents</Th>
                  <Th>Outcome</Th>
                  <Th>Root cause</Th>
                  <Th className="hidden lg:table-cell">Action</Th>
                  <Th align="right" className="hidden md:table-cell">
                    Cost
                  </Th>
                </Tr>
              </Thead>
              <Tbody>
                {(report.rows || []).map((row, i) => (
                  <Tr key={`${row.scenario}-${row.variant}-${i}`}>
                    <Td>
                      <span className="mono text-sm text-ink">{row.scenario}</span>
                      {row.note && <p className="mt-0.5 text-xs text-muted">{row.note}</p>}
                    </Td>
                    <Td className="hidden text-xs text-muted md:table-cell">
                      {row.difficulty || '--'}
                    </Td>
                    <Td className="hidden text-xs text-muted sm:table-cell">
                      {row.variant === 'single' ? 'Single' : 'Multi'}
                    </Td>
                    <Td className="text-xs">{row.status}</Td>
                    <Td className="text-xs">
                      {row.top1 ? (
                        <span className="text-st-resolved">named first</span>
                      ) : row.top3 ? (
                        <span className="text-sev3">ranked {row.rankOfTruth}</span>
                      ) : (
                        <span className="text-sev1">not found</span>
                      )}
                    </Td>
                    <Td className="mono hidden text-xs lg:table-cell">
                      {row.proposedAction || <span className="text-muted">none</span>}
                      {row.unsafeProposal && <span className="ml-1 text-sev1">unsafe</span>}
                    </Td>
                    <Td align="right" className="mono hidden text-xs text-muted md:table-cell">
                      ${row.usd ?? 0}
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          </section>
        </>
      )}
    </div>
  );
}

export default EvalsPage;
