import { ArrowRight, CircleAlert } from 'lucide-react';

import { RichText, TierBadge } from '../../ui/index.js';
import { agentMeta, confidenceTone, pct } from './agentMeta.js';

/**
 * The answer, at the top, in one block.
 *
 * DESIGN.md §4 said "Plan first", and for a run you are watching that is right -- you want
 * to see it think. For a run that has finished it is exactly wrong: it puts three
 * specialists and eight tool calls between a responder and the sentence they opened the
 * page for. So the panel is adaptive, and this is what a finished run leads with.
 *
 * Three questions in the order a person actually asks them:
 *   what is wrong  -> the leading hypothesis, in its own words
 *   how sure       -> a number and a word, on the semantic ramp, never the brand accent
 *   what now       -> the proposed action, or plainly that there is not one
 *
 * "Because" lists the *titles* of the findings the hypothesis cites. The ids are real and
 * stable and belong in the data; a responder reading `f-change-flag-turned-on` at 2am is
 * being handed a database key and asked to do the join themselves.
 */

/**
 * How far the proposed action got. Read from the run, not from the ActionRequest, because
 * this panel is the *run's* account of itself -- the approval card above is Sevline's, and
 * when the two disagree a responder should be able to see both rather than one that has
 * quietly adopted the other's view.
 */
function actionOutcome({ actionRequestId, decision, execution, verification }) {
  if (verification?.actionStatus === 'verified') return { stage: 'verified', verification };
  if (verification?.actionStatus === 'undone') return { stage: 'undone', verification };
  if (verification) return { stage: 'unverified', verification };
  if (execution?.status === 'ok') return { stage: 'executed', execution };
  if (execution) return { stage: 'execute_refused', execution };
  if (decision?.decision === 'reject') return { stage: 'rejected', decision };
  if (decision?.decision === 'expired') return { stage: 'expired', decision };
  if (actionRequestId) return { stage: 'awaiting' };
  return { stage: 'none' };
}

function outcomeLine(outcome) {
  switch (outcome.stage) {
    case 'verified':
      return 'Approved, run, and the service recovered.';
    case 'undone':
      return 'It ran, the service did not recover, and the change was put back.';
    case 'unverified':
      return 'It ran, but recovery could not be confirmed. The change is still in place.';
    case 'executed':
      return 'Approved and run. Waiting on the recovery signal.';
    case 'execute_refused':
      return 'Approved, but the remediation service refused to run it. Nothing changed.';
    case 'rejected':
      return 'A responder rejected this. Nothing ran.';
    case 'expired':
      return 'Nobody answered in time, so this expired. Nothing ran.';
    case 'awaiting':
      return 'Waiting for a human to approve it. Nothing runs until somebody does.';
    default:
      // No ActionRequest at all: the dry run was refused, or Sevline would not take it. The
      // escalation block below says which, so this does not guess.
      return 'Firebreak proposed this but it never reached an approval. See the escalation below.';
  }
}

export function Verdict({
  hypotheses = [],
  proposal,
  findingsById,
  escalation,
  decision,
  execution,
  verification,
  actionRequestId,
  onJump,
  onApprovalClick,
}) {
  const top = hypotheses[0];
  if (!top && !proposal && !escalation) return null;

  const outcome = actionOutcome({ actionRequestId, decision, execution, verification });

  const tone = top ? confidenceTone(top.confidence) : null;
  const evidence = (top?.evidenceIds ?? top?.evidenceRefs ?? [])
    .map((id) => findingsById.get(id))
    .filter(Boolean);

  return (
    <section
      aria-label="Conclusion"
      className="rounded-[var(--radius-panel)] border border-line-strong bg-raised/60"
    >
      {top ? (
        <div className="p-3">
          <div className="flex items-baseline justify-between gap-3">
            <h3 className="meta">Most likely cause</h3>
            <span className={`mono shrink-0 text-xs ${tone.text}`}>
              {pct(top.confidence)} <span className="text-subtle">{tone.word}</span>
            </span>
          </div>

          <p className="mt-1.5 text-base leading-snug font-medium text-balance text-ink">
            {top.cause}
          </p>

          <div className="mono mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-2xs text-subtle">
            {top.service && <span className="text-muted">{top.service}</span>}
            {top.service && top.category && <span aria-hidden>·</span>}
            {top.category && <span>{top.category}</span>}
          </div>

          {evidence.length > 0 && (
            <div className="mt-3">
              <h4 className="meta">Because</h4>
              <ul className="mt-1 space-y-1">
                {evidence.map((finding) => {
                  const { label } = agentMeta(finding.agent);
                  return (
                    <li key={finding.id}>
                      <button
                        type="button"
                        onClick={() => onJump?.(finding.id)}
                        className="group flex w-full items-baseline gap-2 rounded-sm text-left transition-colors duration-(--duration-fast) ease-(--ease-out) hover:bg-raised"
                      >
                        <span
                          aria-hidden
                          className="mt-1.5 size-1 shrink-0 rounded-full bg-line-strong"
                        />
                        <span className="min-w-0 flex-1 text-sm text-muted group-hover:text-ink">
                          <RichText>{finding.title}</RichText>
                        </span>
                        <span className="mono shrink-0 text-2xs text-subtle">{label}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </div>
      ) : null}

      {proposal && (
        // The third question. "What is wrong" and "how sure" are useless to someone at
        // 2am without "so what do I do", and until the approval flow exists this is the
        // only place a run's proposed action is stated on the incident page at all.
        <div className="border-t border-line bg-sunken/40 p-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h4 className="meta">Proposed fix</h4>
            <span className="flex items-center gap-2">
              <TierBadge tier={proposal.tier} />
              <span className="text-2xs text-subtle">not yet actionable</span>
            </span>
          </div>

          <p className="mono mt-1.5 text-sm break-all text-ink">
            {proposal.actionType}
            {'('}
            {Object.entries(proposal.params ?? {})
              .map(([k, v]) => `${k}=${v}`)
              .join(', ')}
            {')'}
          </p>

          {proposal.rationale && (
            <p className="mt-1.5 text-xs leading-relaxed text-muted">
              <RichText>{proposal.rationale}</RichText>
            </p>
          )}

          <dl className="mt-2 grid gap-1.5 sm:grid-cols-2">
            {proposal.blastRadius && (
              <div>
                <dt className="meta">Blast radius</dt>
                <dd className="mt-0.5 text-xs text-muted">
                  <RichText>{proposal.blastRadius}</RichText>
                </dd>
              </div>
            )}
            {proposal.undoPlan && (
              <div>
                <dt className="meta">Undo</dt>
                <dd className="mt-0.5 text-xs text-muted">
                  <RichText>{proposal.undoPlan}</RichText>
                </dd>
              </div>
            )}
          </dl>

          {/* Where the action actually got to, and where to answer it. The panel does not
              offer Approve itself: the decision belongs on the approval card at the top of
              the page, which carries the blast radius, the undo plan and the confirmation
              step. Two Approve buttons on one screen is two places to get it wrong. */}
          <p className="mt-2 border-t border-line/60 pt-1.5 text-2xs text-subtle">
            {outcomeLine(outcome)}
            {outcome.stage === 'awaiting' && onApprovalClick && (
              <>
                {' '}
                <button
                  type="button"
                  className="text-muted underline underline-offset-2 transition-colors hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                  onClick={onApprovalClick}
                >
                  Go to the approval card
                </button>
              </>
            )}
          </p>
        </div>
      )}

      {escalation && !proposal && (
        <div className="flex gap-2.5 border-t border-line bg-sunken/40 p-3 first:border-t-0">
          <CircleAlert className="mt-0.5 size-4 shrink-0 text-st-identified" strokeWidth={1.5} />
          <div className="min-w-0">
            <h4 className="text-sm font-medium text-ink">Firebreak did not propose a fix</h4>
            <p className="mt-0.5 text-xs text-muted">
              <RichText>{escalation.reason}</RichText>
            </p>
            {escalation.whatToCheck?.length > 0 && (
              <ul className="mt-1.5 space-y-0.5">
                {escalation.whatToCheck.map((item) => (
                  <li key={item} className="flex gap-1.5 text-xs text-muted">
                    <ArrowRight className="mt-0.5 size-3 shrink-0 text-subtle" strokeWidth={1.5} />
                    <RichText>{item}</RichText>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
