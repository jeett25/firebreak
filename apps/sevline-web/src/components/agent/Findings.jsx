import { Badge } from '../../ui/index.js';
import { agentMeta, confidenceTone, findingDomId, pct } from './agentMeta.js';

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
      <div className="flex flex-wrap items-center gap-2">
        <Icon className="size-4 shrink-0 text-subtle" strokeWidth={1.5} aria-hidden />
        <span className="text-sm font-medium text-ink">{agentLabel}</span>
        <Badge>{finding.kind}</Badge>
        <span className={`mono ml-auto text-2xs ${tone.text}`}>
          {pct(finding.confidence)} <span className="text-subtle">confidence</span>
        </span>
      </div>
      <p className="mt-1.5 text-sm text-ink">{finding.title}</p>
      <p className="mt-0.5 text-xs text-muted">{finding.body}</p>
      <p className="mono mt-1 text-2xs text-subtle">{finding.id}</p>
    </li>
  );
}

export function Findings({ findings, highlightId }) {
  if (findings.length === 0) return null;
  return (
    <section aria-label="Findings" className="space-y-2">
      <h3 className="meta">Findings</h3>
      <ul className="space-y-2">
        {findings.map((finding) => (
          <Finding key={finding.id} finding={finding} highlighted={finding.id === highlightId} />
        ))}
      </ul>
    </section>
  );
}
