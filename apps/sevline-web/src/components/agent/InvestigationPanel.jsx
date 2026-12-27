import { useRef, useState } from 'react';
import { ArrowDown, RotateCcw } from 'lucide-react';
import { useAgentRun } from '../../api/useAgentRun.js';
import { AiStatusLabel, Button, Disclosure, EmptyState } from '../../ui/index.js';
import { CostMeter } from './CostMeter.jsx';
import { Findings } from './Findings.jsx';
import { Hypotheses } from './Hypotheses.jsx';
import { PlanBlock } from './PlanBlock.jsx';
import { StepTrace } from './StepTrace.jsx';
import { Verdict } from './Verdict.jsx';
import { AI_STATUS_NOTE, agentMeta, findingDomId, formatMs } from './agentMeta.js';
import { useStickToBottom } from './useStickToBottom.js';

const HIGHLIGHT_MS = 1600;

const reducedMotion = () =>
  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/**
 * What the agents did -- ordered by what the reader needs, which is not the same thing at
 * every moment.
 *
 * DESIGN.md §4 specified "Plan first". That is right for a run in flight: you are watching
 * it work, and the plan is how you tell whether it is looking in the right place. It is
 * wrong the moment the run ends, because it puts four specialists and eight tool calls
 * between a responder and the one sentence they opened the page for. So the panel reorders
 * itself:
 *
 *   live     plan, then the trace as it arrives, with the verdict forming underneath
 *   settled  the verdict first, the trace folded away beneath it as an audit trail
 *
 * `aiStatus` comes from the incident rather than from the run, because the incident is the
 * system of record -- the panel narrates Firebreak's state, it does not decide it.
 */
// Shared with IncidentPage, which puts it on the approval list's wrapper.
export const APPROVALS_DOM_ID = 'incident-approvals';

export function InvestigationPanel({ incidentId, aiStatus = 'idle' }) {
  const investigated = aiStatus !== 'unavailable';
  const run = useAgentRun(incidentId, { enabled: investigated });

  if (!investigated) {
    return (
      <div className="panel p-3">
        <PanelHeader aiStatus={aiStatus} />
        <EmptyState
          title="Firebreak did not investigate this incident."
          hint="No agent run exists for it, so there is nothing to show. Runs start from an alert, not from the incident page."
          className="px-0 py-6"
        />
      </div>
    );
  }

  // The approval card lives at the top of the main column, outside this panel. Addressed by
  // DOM id rather than through a prop chain: the panel is three components deep and the only
  // thing it needs is "take me there", which is a scroll, not state.
  const onApprovalClick = () => {
    const el = document.getElementById(APPROVALS_DOM_ID);
    if (!el) return;
    el.scrollIntoView({ block: 'start', behavior: reducedMotion() ? 'auto' : 'smooth' });
    // Focus follows the scroll, or a keyboard user is moved nowhere at all.
    el.querySelector('button, [href], input, textarea')?.focus({ preventScroll: true });
  };

  return <RunPanel run={run} aiStatus={aiStatus} onApprovalClick={onApprovalClick} />;
}

/**
 * The panel itself, given a run rather than fetching one.
 *
 * Split out in Session 9 for the Replays page, which builds the same state by feeding a
 * recorded event log through the same reducer. Sharing the component is the point: a replay
 * that rendered through a second, similar-looking panel would drift from the live one, and
 * the whole claim of a replay is that it shows what the responder saw.
 */
export function RunPanel({ run, aiStatus = 'idle', onApprovalClick }) {
  const [highlightId, setHighlightId] = useState(null);
  const highlightTimer = useRef(null);

  // Every event moves the cost meter, so this is the one value that changes on any
  // arrival — steps merge in place and would not change a length-based signal.
  const { ref: scrollRef, pinned, onScroll, jumpToLatest } = useStickToBottom(run.cost.wallMs);

  const jumpToFinding = (findingId) => {
    const el = document.getElementById(findingDomId(findingId));
    if (el) {
      el.scrollIntoView({ block: 'center', behavior: reducedMotion() ? 'auto' : 'smooth' });
    }
    setHighlightId(findingId);
    clearTimeout(highlightTimer.current);
    highlightTimer.current = setTimeout(() => setHighlightId(null), HIGHLIGHT_MS);
  };

  const pending = !run.plan && run.steps.length === 0;
  const latestFinding = run.findings.at(-1);

  // "Settled" is read off the run, not off the incident. The incident's `aiStatus` is
  // written by Sevline and lags -- INC-13 still says "investigating" on a run that ended
  // hours earlier -- whereas `connection` is derived from the run's own status, which is
  // what decides whether more events are coming. A run parked on a human decision counts
  // as settled: the conclusion is what to lead with either way. One with nothing concluded
  // yet stays in live order however it is labelled.
  const settled =
    run.connection === 'finished' && (run.hypotheses.length > 0 || run.proposal || run.escalation);

  const findingsById = new Map(run.findings.map((f) => [f.id, f]));
  // `toolCalls` is a map keyed by call id, not a list: the reducer merges late-arriving
  // results into the same entry, which an array could not do without a scan.
  const toolCallCount = Object.keys(run.toolCalls).length;

  return (
    <div className="panel flex flex-col">
      <div className="border-b border-line p-3">
        <PanelHeader aiStatus={aiStatus} settled={settled} />
        <ConnectionNotice connection={run.connection} runId={run.runId} onRetry={run.reload} />
      </div>

      <div className="relative">
        <div
          ref={settled ? undefined : scrollRef}
          onScroll={settled ? undefined : onScroll}
          // Following the tail is a live-run behaviour. On a settled run it would scroll
          // the verdict -- the reason the order changes at all -- off the top before the
          // reader sees it, and there is no tail left to follow. The panel also stops
          // capping its height: a finished investigation is a document, not a feed.
          className={
            settled ? 'space-y-5 p-3' : 'max-h-[min(72vh,760px)] space-y-5 overflow-y-auto p-3'
          }
        >
          {settled ? (
            <>
              <Verdict
                hypotheses={run.hypotheses}
                proposal={run.proposal}
                findingsById={findingsById}
                escalation={run.escalation}
                decision={run.decision}
                execution={run.execution}
                verification={run.verification}
                actionRequestId={run.actionRequestId}
                onJump={jumpToFinding}
                onApprovalClick={onApprovalClick}
              />
              <Hypotheses
                hypotheses={run.hypotheses}
                findings={run.findings}
                onJump={jumpToFinding}
                heading={
                  run.hypotheses.length > 1 ? 'Other causes considered' : 'Causes considered'
                }
                skipFirst={run.hypotheses.length > 1}
              />
              <Findings findings={run.findings} highlightId={highlightId} />
              <Disclosure
                title="How Firebreak investigated"
                summary={`${run.steps.length} ${
                  run.steps.length === 1 ? 'step' : 'steps'
                } · ${toolCallCount} ${
                  toolCallCount === 1 ? 'tool call' : 'tool calls'
                } · ${formatMs(run.cost.wallMs)}`}
              >
                <div className="space-y-5">
                  <PlanBlock plan={run.plan} pending={pending} />
                  {run.steps.length > 0 && (
                    <StepTrace
                      steps={run.steps}
                      toolCalls={run.toolCalls}
                      proposal={run.proposal}
                    />
                  )}
                </div>
              </Disclosure>
            </>
          ) : (
            <>
              <PlanBlock plan={run.plan} pending={pending} />
              {run.steps.length > 0 && (
                <StepTrace steps={run.steps} toolCalls={run.toolCalls} proposal={run.proposal} />
              )}
              <Hypotheses
                hypotheses={run.hypotheses}
                findings={run.findings}
                onJump={jumpToFinding}
              />
              <Findings findings={run.findings} highlightId={highlightId} />
            </>
          )}
          <CostMeter cost={run.cost} />
        </div>

        {/* Scoped to the newest finding: a live region around the whole panel would read
            the entire run out again on every event. */}
        <p className="sr-only" aria-live="polite">
          {latestFinding
            ? `New finding from ${agentMeta(latestFinding.agent).label}: ${latestFinding.title}`
            : ''}
        </p>

        {!settled && !pinned && (
          <div className="pointer-events-none absolute inset-x-0 bottom-2 flex justify-center">
            <Button
              variant="secondary"
              size="xs"
              onClick={jumpToLatest}
              className="pointer-events-auto shadow-[var(--shadow-float)]"
            >
              <ArrowDown className="size-3.5" strokeWidth={1.5} aria-hidden />
              Jump to latest
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}

function PanelHeader({ aiStatus, settled = false }) {
  // The incident's `aiStatus` is Sevline's, and it lags: INC-13 still reads
  // "investigating" over a run that ended hours ago, so the panel was promising steps
  // that will never arrive. When the run itself says it is over, say that instead.
  const note =
    settled && ['idle', 'investigating', 'executing'].includes(aiStatus)
      ? AI_STATUS_NOTE.done
      : (AI_STATUS_NOTE[aiStatus] ?? AI_STATUS_NOTE.idle);

  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-base font-medium text-ink">AI investigation</h2>
        <span className="rounded-sm border border-line-strong px-1.5 py-px text-2xs text-subtle">
          Firebreak
        </span>
        <AiStatusLabel status={aiStatus} className="ml-auto" />
      </div>
      <p className="text-xs text-muted">{note}</p>
    </div>
  );
}

/**
 * What the panel knows about its own connection, said quietly and only when it is not the
 * boring case. A panel that silently shows a stale run while the stream is down is the lie
 * this replaced the fixture notice with.
 *
 * `live` says nothing: the steps arriving are the evidence, and a green badge for "working"
 * is noise on a page a responder is reading under pressure.
 */
function ConnectionNotice({ connection, runId, onRetry }) {
  if (connection === 'live' || connection === 'finished') return null;

  const text = {
    connecting: 'Connecting to the agent stream\u2026',
    none: 'Firebreak has no run for this incident yet.',
    offline: 'The agent stream is unreachable. Sevline is unaffected; the run may still be going.',
  }[connection];

  if (!text) return null;

  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 rounded-[var(--radius-control)] border border-line bg-sunken/60 px-2 py-1.5">
      <p className="min-w-0 flex-1 text-xs text-muted">
        {text}
        {runId && <span className="mono ml-1 text-ink">{runId}</span>}
      </p>
      {connection !== 'connecting' && (
        <Button variant="ghost" size="xs" onClick={onRetry}>
          <RotateCcw className="size-3.5" strokeWidth={1.5} aria-hidden />
          Retry
        </Button>
      )}
    </div>
  );
}
