import { useRef, useState } from 'react';
import { ArrowDown, RotateCcw } from 'lucide-react';
import { useAgentRun } from '../../api/useAgentRun.js';
import { AiStatusLabel, Button, EmptyState } from '../../ui/index.js';
import { CostMeter } from './CostMeter.jsx';
import { Findings } from './Findings.jsx';
import { Hypotheses } from './Hypotheses.jsx';
import { PlanBlock } from './PlanBlock.jsx';
import { StepTrace } from './StepTrace.jsx';
import { AI_STATUS_NOTE, agentMeta, findingDomId } from './agentMeta.js';
import { useStickToBottom } from './useStickToBottom.js';

const HIGHLIGHT_MS = 1600;

const reducedMotion = () =>
  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/**
 * What the agents did, in the order a responder reads it: the plan, the trace, the ranked
 * causes, the evidence underneath them, and what it cost. `aiStatus` comes from the
 * incident rather than from the run, because the incident is the system of record — the
 * panel narrates Firebreak's state, it does not decide it.
 */
export function InvestigationPanel({ incidentId, aiStatus = 'idle' }) {
  const investigated = aiStatus !== 'unavailable';
  const run = useAgentRun(incidentId, { enabled: investigated });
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

  const pending = !run.plan && run.steps.length === 0;
  const latestFinding = run.findings.at(-1);

  return (
    <div className="panel flex flex-col">
      <div className="border-b border-line p-3">
        <PanelHeader aiStatus={aiStatus} />
        {run.isMock && <ReplayNotice runId={run.mockRunId} onReplay={run.replay} />}
      </div>

      <div className="relative">
        <div
          ref={scrollRef}
          onScroll={onScroll}
          className="max-h-[min(72vh,760px)] space-y-5 overflow-y-auto p-3"
        >
          <PlanBlock plan={run.plan} pending={pending} />
          {run.steps.length > 0 && (
            <StepTrace steps={run.steps} toolCalls={run.toolCalls} proposal={run.proposal} />
          )}
          <Hypotheses hypotheses={run.hypotheses} findings={run.findings} onJump={jumpToFinding} />
          <Findings findings={run.findings} highlightId={highlightId} />
          <CostMeter cost={run.cost} />
        </div>

        {/* Scoped to the newest finding: a live region around the whole panel would read
            the entire run out again on every event. */}
        <p className="sr-only" aria-live="polite">
          {latestFinding
            ? `New finding from ${agentMeta(latestFinding.agent).label}: ${latestFinding.title}`
            : ''}
        </p>

        {!pinned && (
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

function PanelHeader({ aiStatus }) {
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-base font-medium text-ink">AI investigation</h2>
        <span className="rounded-sm border border-line-strong px-1.5 py-px text-2xs text-subtle">
          Firebreak
        </span>
        <AiStatusLabel status={aiStatus} className="ml-auto" />
      </div>
      <p className="text-xs text-muted">{AI_STATUS_NOTE[aiStatus] ?? AI_STATUS_NOTE.idle}</p>
    </div>
  );
}

/**
 * Said once, quietly, and not styled as an error: the panel is replaying a recording, and
 * claiming a live agent run on the owner's own screen would be a lie. It goes away with
 * the fixture when the real stream lands in Session 6.
 */
function ReplayNotice({ runId, onReplay }) {
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 rounded-[var(--radius-control)] border border-line bg-sunken/60 px-2 py-1.5">
      <p className="min-w-0 flex-1 text-xs text-muted">
        Recorded run <span className="mono text-ink">{runId}</span>, replayed here while the agents
        are being built. Nothing is running now.
      </p>
      <Button variant="ghost" size="xs" onClick={onReplay}>
        <RotateCcw className="size-3.5" strokeWidth={1.5} aria-hidden />
        Replay
      </Button>
    </div>
  );
}
