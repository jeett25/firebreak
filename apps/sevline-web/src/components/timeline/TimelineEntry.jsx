import { STATUS_LABEL, formatClockSeconds, timeAgo, timeTooltip } from '../../lib/format.js';
import { RichText } from '../../ui/Time.jsx';
import { Tooltip } from '../../ui/Tooltip.jsx';
import { agentMeta } from '../agent/agentMeta.js';
import { AGENT_EVENT_TYPES } from './eventTypes.js';
import { FindingBody } from './FindingBody.jsx';

/**
 * How each event type reads as a sentence. Written from the actor's side ("Priya moved
 * it…") so the stream scans as a narrative rather than a table of enum values.
 */
function describe(event) {
  const who = event.actor?.name ?? 'Someone';
  const action = event.data?.actionType;
  switch (event.type) {
    case 'created':
      return `${who} reported the incident as ${event.to}`;
    case 'status_changed':
      return `${who} moved it from ${STATUS_LABEL[event.from]} to ${STATUS_LABEL[event.to]}`;
    case 'severity_changed':
      return `${who} changed severity from ${event.from} to ${event.to}`;
    case 'commander_assigned':
      return `${who} took command`;
    case 'edited':
      return `${who} ${event.body.charAt(0).toLowerCase()}${event.body.slice(1)}`;
    case 'postmortem_updated':
      return `${who} updated the postmortem`;
    case 'note':
      return who;
    case 'agent_finding':
      // The headline is the finding's own title. This used to read "change reported a
      // finding" for every one of them -- seven identical sentences down the page, with
      // the actual news demoted into a card underneath. Which agent reported it is
      // provenance and now sits with the other provenance, under the claim.
      return event.data?.title ?? `${agentMeta(event.data?.agent).label} reported a finding`;
    case 'action_proposed':
      return `${who} proposed ${action ?? 'an action'}`;
    case 'action_approved':
      return `${who} approved ${action ?? 'the action'}`;
    case 'action_rejected':
      return `${who} rejected ${action ?? 'the action'}`;
    case 'action_executed':
      return `${who} ran ${action ?? 'the action'}`;
    case 'action_verified':
      return `${who} verified the service recovered`;
    case 'action_failed':
      return `${who} reported that the action failed`;
    case 'action_undone':
      return `${who} undid ${action ?? 'the action'}`;
    // Not "${who} expired it": nobody did this. The subject is the proposal, because the
    // event is that a question went unanswered, and naming an actor would imply a decision.
    case 'action_expired':
      return `${action ?? 'The proposed action'} expired unanswered`;
    case 'postmortem_drafted':
      return `${who} drafted a postmortem`;
    case 'postmortem_draft_accepted':
      return `${who} accepted the draft for editing`;
    case 'ai_escalated':
      return `${who} escalated to a human`;
    case 'agent_run_started':
      return 'Firebreak started investigating';
    default:
      return who;
  }
}

// The marker colour is the one place an event's kind is encoded as colour. It follows
// meaning, not source: a rejection is not "bad", it is a decision.
const MARKER = {
  created: 'bg-line-strong',
  note: 'bg-muted',
  status_changed: 'bg-st-monitoring',
  severity_changed: 'bg-sev2',
  commander_assigned: 'bg-ink',
  action_proposed: 'bg-accent',
  action_approved: 'bg-st-resolved',
  action_rejected: 'bg-sev2',
  action_executed: 'bg-live',
  action_verified: 'bg-st-resolved',
  action_failed: 'bg-sev1',
  action_undone: 'bg-sev2',
  // Muted, not a severity colour: an expiry is a lapse, not a failure of the system.
  action_expired: 'bg-muted',
  ai_escalated: 'bg-sev2',
  postmortem_draft_accepted: 'bg-st-monitoring',
};

export function TimelineEntry({ event, onEvidenceClick }) {
  const byAgent = AGENT_EVENT_TYPES.includes(event.type);
  const marker = MARKER[event.type] ?? 'bg-line-strong';
  const finding = event.type === 'agent_finding' ? event.data : null;

  return (
    <li
      className="relative grid grid-cols-[auto_1fr] gap-x-3 pb-4 last:pb-0"
      // New events slide in; a re-render must not replay it, which is why the animation
      // is declared inline on mount rather than driven by a state flag.
      style={{ animation: 'slide-up-in var(--duration-base) var(--ease-out)' }}
    >
      <span className="relative z-10 mt-1.5">
        <span aria-hidden className={`block size-2 rounded-full ring-4 ring-canvas ${marker}`} />
      </span>

      <div className="min-w-0">
        <p className="flex flex-wrap items-baseline gap-x-2 text-sm">
          <span className={event.type === 'note' || finding ? 'font-medium text-ink' : 'text-ink'}>
            <RichText>{describe(event)}</RichText>
          </span>
          {/* The agent's work is marked, not decorated: a small quiet label, the same
              visual language as a person's row (DESIGN.md §2). */}
          {byAgent && (
            <span className="meta rounded-sm border border-accent/35 px-1 py-px text-accent/80">
              Firebreak
            </span>
          )}
          {/* DESIGN.md §5 makes relative time the primary form, and for a header or a
              list that is right. In the timeline it is not: seven rows all reading
              "11h ago" neither order themselves against each other nor line up with the
              latency graph someone has open beside them. So the clock leads here and the
              relative form moves into the tooltip, where the UTC value already was. */}
          <Tooltip
            content={
              <span className="grid gap-0.5">
                <span>{timeAgo(event.createdAt)}</span>
                <span className="mono text-subtle whitespace-pre-line">
                  {timeTooltip(event.createdAt)}
                </span>
              </span>
            }
          >
            <time
              dateTime={event.createdAt}
              tabIndex={0}
              className="mono cursor-default text-xs text-subtle tabular-nums"
            >
              {formatClockSeconds(event.createdAt)}
            </time>
          </Tooltip>
        </p>

        {finding ? (
          <FindingBody finding={finding} onEvidenceClick={onEvidenceClick} />
        ) : (
          event.body &&
          event.type !== 'edited' && (
            // Agent-written text has passed through a model that reads attacker-
            // controllable logs, so it is rendered as plain text and never as markup.
            <p className="mt-1 max-w-prose text-sm whitespace-pre-wrap text-ink/85">{event.body}</p>
          )
        )}
      </div>
    </li>
  );
}
