import { TIER_INFO } from '@sevline/shared/action.js';
import cn from 'clsx';

/**
 * Model-written prose, rendered as text and nothing else. The rationale, blast radius
 * and undo plan are produced by an agent that reads logs and traces an attacker can
 * write into (PROJECT.md §8.5), so no markdown or HTML is interpreted here: a link or a
 * fake button injected through a log line must never appear on the approval surface.
 */
export function PlainText({ children, className }) {
  if (!children) return <span className="text-subtle">Not stated.</span>;
  return (
    <p className={cn('max-w-prose text-sm whitespace-pre-wrap text-ink/90', className)}>
      {children}
    </p>
  );
}

function Section({ title, children }) {
  return (
    <section>
      <h4 className="meta mb-1">{title}</h4>
      {children}
    </section>
  );
}

/**
 * The finding ids the agent cited. The findings themselves live in the investigation
 * panel, so a chip only carries its id and reports the click upwards.
 */
function EvidenceChips({ refs, onEvidenceClick }) {
  if (!refs?.length) return <p className="text-sm text-subtle">No findings were cited.</p>;
  return (
    <ul className="flex flex-wrap gap-1.5">
      {refs.map((id) => (
        <li key={id}>
          {onEvidenceClick ? (
            <button
              type="button"
              onClick={() => onEvidenceClick(id)}
              className="mono rounded-sm border border-line-strong px-1.5 py-px text-xs text-muted transition-colors duration-(--duration-fast) ease-(--ease-out) hover:border-accent/60 hover:text-ink"
            >
              {id}
            </button>
          ) : (
            <span className="mono rounded-sm border border-line px-1.5 py-px text-xs text-muted">
              {id}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}

function DryRun({ dryRun }) {
  const empty = !dryRun || (typeof dryRun === 'object' && Object.keys(dryRun).length === 0);
  if (empty) {
    return <p className="text-sm text-subtle">No dry run was recorded for this action.</p>;
  }
  const text = typeof dryRun === 'string' ? dryRun : JSON.stringify(dryRun, null, 2);
  return (
    <pre className="mono max-h-56 overflow-auto rounded-[var(--radius-control)] border border-line bg-sunken p-2.5 text-xs leading-relaxed text-ink/90">
      {text}
    </pre>
  );
}

export function ActionDetails({ action, onEvidenceClick }) {
  return (
    <div className="grid gap-4">
      <Section title="Why">
        <PlainText>{action.rationale}</PlainText>
      </Section>
      <Section title="Evidence">
        <EvidenceChips refs={action.evidenceRefs} onEvidenceClick={onEvidenceClick} />
      </Section>
      <div className="grid gap-4 sm:grid-cols-2">
        <Section title="Blast radius">
          <PlainText>{action.blastRadius}</PlainText>
        </Section>
        <Section title="Undo plan">
          <PlainText>{action.undoPlan}</PlainText>
        </Section>
      </div>
      <Section title="Dry run">
        <DryRun dryRun={action.dryRun} />
      </Section>
      <p className="text-xs text-subtle">{TIER_INFO[action.tier]}</p>
    </div>
  );
}
