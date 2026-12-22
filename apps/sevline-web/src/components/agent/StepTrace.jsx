import { GitMerge, Split } from 'lucide-react';
import { LiveDot, TierBadge } from '../../ui/index.js';
import { ToolCall } from './ToolCall.jsx';
import { agentMeta, formatMs } from './agentMeta.js';

/**
 * The specialists are dispatched with a fan-out and joined with a reducer (PROJECT.md
 * §8.3), so their steps arrive interleaved. Grouping consecutive specialist steps lets
 * the trace draw them as concurrent lanes instead of a numbered list, which would claim
 * an ordering the run never had.
 */
export function groupSteps(steps, dispatched) {
  const specialists = new Set(dispatched ?? []);
  const groups = [];
  for (const step of steps) {
    const parallel = specialists.has(step.agent);
    const last = groups.at(-1);
    if (parallel && last?.kind === 'parallel') last.steps.push(step);
    else groups.push({ kind: parallel ? 'parallel' : 'serial', steps: [step] });
  }
  return groups;
}

function StepHead({ step }) {
  const { label: agentLabel, icon: Icon } = agentMeta(step.agent);
  const running = step.status === 'running';
  return (
    <div className="flex items-center gap-2">
      <Icon className="size-4 shrink-0 text-subtle" strokeWidth={1.5} aria-hidden />
      <span className="text-sm font-medium text-ink">{agentLabel}</span>
      <span className="truncate text-sm text-muted">{step.label}</span>
      <span className="ml-auto flex shrink-0 items-center gap-1.5">
        {running ? (
          <>
            <LiveDot />
            <span className="text-2xs text-live">running</span>
          </>
        ) : (
          <span className="mono text-2xs text-muted">{formatMs(step.durationMs)}</span>
        )}
      </span>
    </div>
  );
}

function ToolCalls({ calls }) {
  if (calls.length === 0) return null;
  return (
    <ul className="mt-2 space-y-1">
      {calls.map((call) => (
        <ToolCall key={call.id} call={call} />
      ))}
    </ul>
  );
}

/**
 * Four lanes starting from one point and ending at one point. The duration bars share a
 * left origin on purpose: it is the one drawing that makes "these ran at the same time"
 * unarguable, where four stacked rows with durations beside them read as a sequence.
 */
function ParallelGroup({ steps, callsFor }) {
  const done = steps.filter((s) => s.status === 'done');
  const longest = Math.max(...done.map((s) => s.durationMs ?? 0), 1);

  return (
    <li className="relative pl-5">
      <Split
        className="absolute top-0.5 -left-[5px] size-4 bg-surface text-subtle"
        strokeWidth={1.5}
        aria-hidden
      />
      <div className="rounded-[var(--radius-control)] border border-dashed border-line-strong/70 p-2.5">
        <p className="flex items-baseline gap-2 text-xs text-muted">
          <span className="text-ink">{steps.length} specialists in parallel</span>
          <span className="mono text-2xs text-subtle">
            {done.length}/{steps.length} done
          </span>
        </p>

        <div className="mt-2 grid grid-cols-[auto_1fr] items-center gap-x-2 gap-y-1">
          {steps.map((step) => (
            <Lane key={step.id} step={step} longest={longest} />
          ))}
        </div>

        <ul className="mt-3 space-y-2">
          {steps.map((step) => (
            <li
              key={step.id}
              className="rounded-[var(--radius-control)] border-l-2 border-line-strong bg-raised/50 p-2"
              style={{ animation: 'slide-up-in var(--duration-base) var(--ease-out)' }}
            >
              <StepHead step={step} />
              <ToolCalls calls={callsFor(step.id)} />
            </li>
          ))}
        </ul>
      </div>
    </li>
  );
}

function Lane({ step, longest }) {
  const { label } = agentMeta(step.agent);
  const running = step.status === 'running';
  return (
    <>
      <span className="mono text-2xs text-subtle">{label}</span>
      {running ? (
        <span className="flex h-2 items-center gap-1.5">
          <LiveDot />
          <span className="text-2xs text-live">running</span>
        </span>
      ) : (
        <span className="flex h-2 items-center gap-1.5">
          <span
            className="h-1.5 rounded-sm bg-line-strong"
            style={{ width: `${Math.max(((step.durationMs ?? 0) / longest) * 100, 4)}%` }}
            aria-hidden
          />
          <span className="mono text-2xs text-subtle">{formatMs(step.durationMs)}</span>
        </span>
      )}
    </>
  );
}

function SerialStep({ step, callsFor }) {
  const running = step.status === 'running';
  return (
    <li
      className="relative pl-5"
      style={{ animation: 'slide-up-in var(--duration-base) var(--ease-out)' }}
    >
      <span
        className={`absolute top-2 left-0 size-1.5 rounded-full ${running ? 'bg-live' : 'bg-line-strong'}`}
        aria-hidden
      />
      <StepHead step={step} />
      <ToolCalls calls={callsFor(step.id)} />
    </li>
  );
}

function ConvergeNode({ count }) {
  return (
    <li className="relative pl-5 text-xs text-subtle">
      <GitMerge
        className="absolute top-0 -left-[5px] size-4 bg-surface text-subtle"
        strokeWidth={1.5}
        aria-hidden
      />
      {count} specialist results joined back to the Commander
    </li>
  );
}

/**
 * The run's outcome, kept to one line. The approval card itself is the incident page's
 * own component — repeating it here would give a responder two places to approve from.
 */
function ProposalNote({ proposal }) {
  return (
    <li className="relative pl-5">
      <span className="absolute top-2 left-0 size-1.5 rounded-full bg-accent" aria-hidden />
      <div className="flex flex-wrap items-center gap-2 text-sm text-muted">
        <span className="text-ink">Proposed</span>
        <code className="mono rounded-sm bg-sunken px-1.5 py-px text-xs text-ink">
          {proposal.actionType}
          {proposal.params ? `(${Object.values(proposal.params).join(', ')})` : ''}
        </code>
        <TierBadge tier={proposal.tier} />
        <span className="text-xs">waiting on a human decision</span>
      </div>
    </li>
  );
}

// Which agents fan out is a property of the system, not of a single run's plan: a run
// whose `plan` event has not arrived yet still needs its specialist steps grouped.
const STATIC_SPECIALISTS = { metrics: 1, tracelog: 1, change: 1, knowledge: 1 };

export function StepTrace({ steps, toolCalls, proposal }) {
  const callsFor = (stepId) => Object.values(toolCalls).filter((c) => c.stepId === stepId);
  const groups = groupSteps(steps, Object.keys(STATIC_SPECIALISTS));

  return (
    <section aria-label="Steps" className="space-y-2">
      <h3 className="meta">Steps</h3>
      <ol className="relative space-y-3 before:absolute before:top-1 before:bottom-1 before:left-[3px] before:w-px before:bg-line">
        {groups.map((group, i) => (
          <Group
            key={group.steps[0].id + group.kind}
            group={group}
            next={groups[i + 1]}
            callsFor={callsFor}
          />
        ))}
        {proposal && <ProposalNote proposal={proposal} />}
      </ol>
    </section>
  );
}

function Group({ group, next, callsFor }) {
  if (group.kind === 'serial') {
    return <SerialStep step={group.steps[0]} callsFor={callsFor} />;
  }
  return (
    <>
      <ParallelGroup steps={group.steps} callsFor={callsFor} />
      {next && <ConvergeNode count={group.steps.length} />}
    </>
  );
}
