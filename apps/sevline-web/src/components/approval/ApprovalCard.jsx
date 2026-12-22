import { can, deniedMessage } from '@sevline/shared/roles.js';
import { ShieldCheck } from 'lucide-react';
import cn from 'clsx';
import { useAuth } from '../../auth/AuthContext.jsx';
import { formatDateTimeLong, formatUtc, timeAgo } from '../../lib/format.js';
import { TierBadge, Tooltip } from '../../ui/index.js';
import { ACTION_STATUS, isDecided } from './actionStatus.js';
import { ActionDetails } from './ActionDetails.jsx';
import { ActionSummary } from './ActionSummary.jsx';
import { DecisionBar } from './DecisionBar.jsx';
import { DecisionRecord } from './DecisionRecord.jsx';

function StatusBadge({ status }) {
  const entry = ACTION_STATUS[status] ?? { label: status, tone: 'border-line-strong text-muted' };
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-sm border px-1.5 py-px text-xs font-medium',
        entry.tone,
      )}
    >
      {entry.label}
    </span>
  );
}

function AutoApprovedNote({ action }) {
  return (
    <div className="flex items-start gap-2.5 border-t border-line bg-sunken/40 px-4 py-3 text-sm">
      <ShieldCheck className="mt-px size-4 shrink-0 text-tier1" strokeWidth={1.5} aria-hidden />
      <p className="text-muted">
        <span className="text-ink">Tier {action.tier}: approved by policy, not by a person.</span>{' '}
        You are being notified, not asked. Only tier 2 actions stop and wait for an approval.
      </p>
    </div>
  );
}

function Footer({ action, incidentId }) {
  if (isDecided(action)) return <DecisionRecord action={action} />;
  if (action.status === 'expired') {
    return (
      <p className="border-t border-line bg-sunken/40 px-4 py-3 text-sm text-muted">
        This proposal expired before anyone answered it. Nothing ran.
      </p>
    );
  }
  if (action.status !== 'proposed') return <AutoApprovedNote action={action} />;
  return <ApprovalGate action={action} incidentId={incidentId} />;
}

// A reporter cannot decide, so the card does not offer a button it already knows the
// server will answer with FORBIDDEN. The capability message is the server's own wording.
function ApprovalGate({ action, incidentId }) {
  const { user } = useAuth();
  if (!can(user?.role, 'action:decide')) {
    return (
      <p className="border-t border-line bg-sunken/40 px-4 py-3 text-sm text-muted">
        {deniedMessage('action:decide')}. A responder has been asked to decide.
      </p>
    );
  }
  return <DecisionBar action={action} incidentId={incidentId} />;
}

function announcement(action) {
  if (!isDecided(action)) return '';
  const who = action.decidedBy?.name ?? 'a responder';
  const verb = action.status === 'rejected' ? 'rejected' : 'approved';
  return `${action.actionType} ${verb} by ${who}.`;
}

/**
 * One proposed fix, and the decision about it. This is the human-in-the-loop gate: the
 * action and its params are the headline, everything else on the card exists to answer
 * "should this run". It is deliberately built from hierarchy and a hard border rather
 * than any decoration, and it never acts optimistically — the buttons wait for the
 * server, because the thing on the other side touches production.
 */
export function ApprovalCard({ action, incident, onEvidenceClick, className }) {
  const incidentId = incident?.id ?? action.incident;
  const awaiting = action.status === 'proposed';
  return (
    <article
      aria-labelledby={`action-${action.id}-title`}
      className={cn(
        'panel overflow-hidden',
        awaiting && 'border-line-strong',
        // A tier 2 proposal carries a coloured edge, not a glow (DESIGN.md §1).
        action.tier === 2 && 'border-l-2 border-l-tier2',
        className,
      )}
    >
      <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 border-b border-line px-4 py-3">
        <div className="min-w-0">
          <p className="meta">{awaiting ? 'Approval needed' : 'Proposed fix'}</p>
          <div id={`action-${action.id}-title`} className="mt-1.5">
            <ActionSummary action={action} size="lg" />
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-1.5">
          <TierBadge tier={action.tier} />
          <StatusBadge status={action.status} />
        </div>
      </header>

      <div className="px-4 py-3.5">
        <p className="mb-3.5 text-xs text-subtle">
          Proposed by {action.requestedBy?.name ?? 'Firebreak'}
          {action.createdAt && (
            <>
              {' · '}
              <Tooltip
                content={
                  <span className="block font-mono text-2xs leading-relaxed">
                    {formatDateTimeLong(action.createdAt)}
                    <br />
                    {formatUtc(action.createdAt)}
                  </span>
                }
              >
                <time dateTime={new Date(action.createdAt).toISOString()} tabIndex={0}>
                  {timeAgo(action.createdAt)}
                </time>
              </Tooltip>
            </>
          )}
        </p>
        <ActionDetails action={action} onEvidenceClick={onEvidenceClick} />
      </div>

      {/* The outcome has to be announced: the buttons disappear and are replaced by the
          record, which a screen reader would otherwise never hear about. The region sits
          outside the footer on purpose — a live region wrapped around the reject form
          would read every keystroke in the reason box back to the user. */}
      <p role="status" className="sr-only">
        {announcement(action)}
      </p>
      <Footer action={action} incidentId={incidentId} />
    </article>
  );
}
