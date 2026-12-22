import { Check, X } from 'lucide-react';
import { formatDateTimeLong, formatUtc, timeAgo } from '../../lib/format.js';
import { Tooltip } from '../../ui/index.js';
import { PlainText } from './ActionDetails.jsx';

/**
 * What replaces the buttons once someone has decided. The record is the point of the
 * card after the fact: who answered, when, and the reason they gave — a rejection
 * reason is what the agent and the next responder learn from.
 */
export function DecisionRecord({ action }) {
  const approved = action.status !== 'rejected';
  const Icon = approved ? Check : X;
  return (
    <div className="border-t border-line bg-sunken/40 px-4 py-3">
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
        <Icon
          className={approved ? 'size-4 text-st-resolved' : 'size-4 text-sev1'}
          strokeWidth={1.5}
          aria-hidden
        />
        <span className="font-medium text-ink">{approved ? 'Approved' : 'Rejected'}</span>
        <span className="text-muted">
          by {action.decidedBy?.name ?? 'a responder'}
          {action.decidedAt && (
            <>
              {', '}
              <Tooltip
                content={
                  <span className="block font-mono text-2xs leading-relaxed">
                    {formatDateTimeLong(action.decidedAt)}
                    <br />
                    {formatUtc(action.decidedAt)}
                  </span>
                }
              >
                <time dateTime={new Date(action.decidedAt).toISOString()} tabIndex={0}>
                  {timeAgo(action.decidedAt)}
                </time>
              </Tooltip>
            </>
          )}
        </span>
      </p>
      {action.decisionReason && (
        <div className="mt-2">
          <h4 className="meta mb-1">Reason</h4>
          <PlainText>{action.decisionReason}</PlainText>
        </div>
      )}
    </div>
  );
}
