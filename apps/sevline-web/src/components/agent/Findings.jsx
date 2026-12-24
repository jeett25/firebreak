import { RichText } from '../../ui/index.js';
import { agentMeta, confidenceTone, findingDomId, kindLabel, pct } from './agentMeta.js';

/**
 * Findings are the evidence the hypotheses point at, so each one carries a stable DOM id:
 * the evidence chips scroll to these nodes, and the id has to survive re-renders as the
 * run streams in. `data-highlight` drives a short tint rather than a lasting selection —
 * it answers "which one moved" and then gets out of the way.
 */
function Finding({ finding, highlighted }) {
  const { label: agentLabel, icon: Icon } = agentMeta(finding.agent);
  const tone = confidenceTone(finding.confidence);
  return (
    <li
      id={findingDomId(finding.id)}
      data-highlight={highlighted || undefined}
      className="scroll-mt-10 rounded-[var(--radius-control)] border border-line bg-raised/40 p-2.5 transition-colors duration-(--duration-base) ease-(--ease-out) data-[highlight]:border-accent data-[highlight]:bg-accent-soft"
      style={{ animation: 'slide-up-in var(--duration-base) var(--ease-out)' }}
    >
      {/* The claim leads. The agent name and the kind used to sit on the first line in
          full-size type, which made every card open with "Change" -- true, and not the
          thing being claimed. They are provenance, so they read as provenance. */}
      <p className="text-sm leading-snug text-ink">
        <RichText>{finding.title}</RichText>
      </p>

      {finding.body && (
        <p className="mt-1 text-xs leading-relaxed text-muted">
          <RichText>{finding.body}</RichText>
        </p>
      )}

      <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-line/60 pt-1.5">
        <Icon className="size-3.5 shrink-0 text-subtle" strokeWidth={1.5} aria-hidden />
        <span className="mono text-2xs text-subtle">{agentLabel}</span>
        <span className="mono text-2xs text-subtle" aria-hidden>
          ·
        </span>
        <span className="mono text-2xs text-subtle">{kindLabel(finding.kind)}</span>
        {/* The id is the identity the evidence chips link on, so it stays reachable and
            copyable -- as a tooltip on the confidence, not as a line of visible noise. */}
        <span className={`mono ml-auto text-2xs ${tone.text}`} title={finding.id}>
          {pct(finding.confidence)} <span className="text-subtle">{tone.word}</span>
        </span>
      </div>
    </li>
  );
}

export function Findings({ findings, highlightId }) {
  if (findings.length === 0) return null;
  return (
    <section aria-label="Findings" className="space-y-2">
      <h3 className="meta">Evidence · {findings.length} findings</h3>
      <ul className="space-y-2">
        {findings.map((finding) => (
          <Finding key={finding.id} finding={finding} highlighted={finding.id === highlightId} />
        ))}
      </ul>
    </section>
  );
}
