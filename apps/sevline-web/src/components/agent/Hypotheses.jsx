import { CircleCheck } from 'lucide-react';
import { RichText } from '../../ui/index.js';
import { confidenceTone, pct } from './agentMeta.js';

/**
 * Confidence as a bar and as a word and as a number. The bar is the scan; the number is
 * the fact. A bar alone is unreadable to a screen reader and ambiguous at small widths,
 * and this is a number people make a decision against.
 */
function ConfidenceBar({ confidence }) {
  const tone = confidenceTone(confidence);
  return (
    <div className="flex items-center gap-2">
      <div className="h-1 w-20 shrink-0 overflow-hidden rounded-sm bg-sunken" aria-hidden>
        <div
          className={`h-full rounded-sm ${tone.bar}`}
          style={{ width: `${Math.max(confidence * 100, 2)}%` }}
        />
      </div>
      <span className={`mono text-2xs ${tone.text}`}>
        {pct(confidence)} <span className="text-subtle">{tone.word}</span>
      </span>
    </div>
  );
}

/**
 * An evidence chip is a link to a finding, so it is a real button with a description of
 * where it goes. Scrolling without the brief highlight leaves the reader hunting for
 * which of five findings just moved under their eyes.
 */
function EvidenceChip({ findingId, finding, onJump }) {
  const label = finding ? finding.title : findingId;
  return (
    <button
      type="button"
      onClick={() => onJump(findingId)}
      aria-label={`Jump to finding: ${label}`}
      // The chip used to render `findingId`, which is a database key: a responder at 2am
      // was handed `f-change-flag-turned-on` and left to do the join by eye. The id is
      // still the identity and still in the tooltip; the label is now the claim.
      className={`max-w-[18rem] truncate rounded-sm border border-line bg-raised px-1.5 py-px text-2xs transition-colors duration-(--duration-fast) ease-(--ease-out) hover:border-line-strong hover:text-ink ${
        finding ? 'text-muted' : 'mono text-subtle'
      }`}
      title={finding ? `${label}\n${findingId}` : findingId}
    >
      {label}
    </button>
  );
}

function Hypothesis({ hypothesis, rank, findingsById, onJump }) {
  const selected = rank === 0;
  const ruledOut = hypothesis.confidence < 0.15;
  return (
    <li
      className={`rounded-[var(--radius-control)] border p-2.5 ${
        selected ? 'border-accent/60 bg-accent-soft' : 'border-line bg-raised/40'
      }`}
      style={{ animation: 'slide-up-in var(--duration-base) var(--ease-out)' }}
    >
      <div className="flex items-start gap-2">
        <span className="mono mt-0.5 shrink-0 text-2xs text-subtle">{rank + 1}</span>
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex items-start justify-between gap-2">
            <p className={`text-sm ${selected ? 'font-medium text-ink' : 'text-muted'}`}>
              <RichText>{hypothesis.cause}</RichText>
            </p>
            {selected && (
              <span className="inline-flex shrink-0 items-center gap-1 text-2xs text-accent">
                <CircleCheck className="size-3.5" strokeWidth={1.5} aria-hidden />
                selected
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <ConfidenceBar confidence={hypothesis.confidence} />
            <span className="mono text-2xs text-subtle">
              {hypothesis.service} · {hypothesis.category}
            </span>
          </div>

          <p className={`text-xs ${ruledOut ? 'text-subtle' : 'text-muted'}`}>
            <RichText>{hypothesis.reasoning}</RichText>
          </p>

          {hypothesis.evidenceIds?.length > 0 && (
            <div className="flex flex-wrap items-center gap-1">
              <span className="text-2xs text-subtle">evidence</span>
              {hypothesis.evidenceIds.map((id) => (
                <EvidenceChip key={id} findingId={id} finding={findingsById[id]} onJump={onJump} />
              ))}
            </div>
          )}
        </div>
      </div>
    </li>
  );
}

/**
 * `skipFirst` drops the leading hypothesis from the list: on a settled run the Verdict
 * above has already stated it in full, and repeating it immediately underneath reads as a
 * rendering bug. The ranks still count from 1 so the numbering matches the real ranking.
 */
export function Hypotheses({
  hypotheses,
  findings,
  onJump,
  heading = 'Hypotheses',
  skipFirst = false,
}) {
  if (hypotheses.length === 0) return null;
  const findingsById = Object.fromEntries(findings.map((f) => [f.id, f]));
  const consideredCount = hypotheses.length - 1;
  const shown = skipFirst ? hypotheses.slice(1) : hypotheses;
  if (shown.length === 0) return null;

  return (
    <section aria-label={heading} className="space-y-2">
      <h3 className="meta">{heading}</h3>
      <ol className="space-y-2">
        {shown.map((h, i) => (
          <Hypothesis
            key={h.id}
            hypothesis={h}
            rank={skipFirst ? i + 1 : i}
            findingsById={findingsById}
            onJump={onJump}
          />
        ))}
      </ol>
      {consideredCount > 0 && !skipFirst && (
        // The ruled-out causes are why the top one is credible, so the panel says out
        // loud that they were scored rather than skipped.
        <p className="text-2xs text-subtle">
          {consideredCount} other {consideredCount === 1 ? 'cause was' : 'causes were'} considered
          and scored low.
        </p>
      )}
    </section>
  );
}
