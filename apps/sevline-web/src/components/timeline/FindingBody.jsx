import { RichText } from '../../ui/Time.jsx';
import { agentMeta, confidenceTone, kindLabel } from '../agent/agentMeta.js';

/**
 * An `agent_finding` event's structured payload. The finding's own id is put on the DOM
 * node so the approval card's evidence chips and the investigation panel can scroll to it.
 */
export function FindingBody({ finding, onEvidenceClick }) {
  const confidence = typeof finding.confidence === 'number' ? finding.confidence : null;
  const { label: agentLabel, icon: Icon } = agentMeta(finding.agent);
  const tone = confidenceTone(confidence ?? 0);

  return (
    <div
      id={`finding-${finding.findingId}`}
      // scroll-margin, so landing here from an evidence chip does not tuck the row under
      // the sticky top bar.
      className="mt-1.5 scroll-mt-20 rounded-[var(--radius-control)] border border-line bg-surface/60 p-2.5"
    >
      {/* The title is the timeline row's own headline now, so it is not repeated here.
          What is left is the reasoning and its provenance, which is what the card is
          actually for: the row says what was found, the card says how it is known. */}
      {finding.body && (
        <p className="max-w-prose text-sm leading-relaxed whitespace-pre-wrap text-muted">
          <RichText>{finding.body}</RichText>
        </p>
      )}

      {finding.data?.promql && <Query label="PromQL" value={finding.data.promql} />}
      {finding.data?.flag && (
        <Query
          label="Flag"
          value={`${finding.data.flag}: ${finding.data.from ?? '?'} → ${finding.data.to ?? '?'}${
            finding.data.at ? ` at ${finding.data.at}` : ''
          }`}
        />
      )}
      {finding.data?.trace && (
        <Query
          label="Trace"
          value={`${finding.data.trace}${finding.data.span ? `  ${finding.data.span}` : ''}`}
        />
      )}
      {Array.isArray(finding.data?.citations) && finding.data.citations.length > 0 && (
        <ul className="mt-1.5 flex flex-wrap items-center gap-1.5">
          <li className="meta">Sources</li>
          {finding.data.citations.map((citation) => (
            <li key={citation}>
              <button
                type="button"
                onClick={() => onEvidenceClick?.(citation)}
                className="mono rounded-sm border border-line px-1.5 py-px text-xs text-muted transition-colors duration-(--duration-fast) hover:border-accent/50 hover:text-ink"
              >
                {citation}
              </button>
            </li>
          ))}
        </ul>
      )}

      <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-line/60 pt-1.5">
        <Icon className="size-3.5 shrink-0 text-subtle" strokeWidth={1.5} aria-hidden />
        <span className="mono text-2xs text-subtle">{agentLabel}</span>
        <span className="mono text-2xs text-subtle" aria-hidden>
          ·
        </span>
        <span className="mono text-2xs text-subtle">{kindLabel(finding.kind)}</span>
        {confidence !== null && (
          // Confidence as a number and a bar: colour and width are never the only
          // signal (DESIGN.md §5).
          <span className="ml-auto flex items-center gap-1.5" title={finding.findingId}>
            <span className={`mono text-2xs ${tone.text}`}>
              {Math.round(confidence * 100)}% <span className="text-subtle">{tone.word}</span>
            </span>
            <span aria-hidden className="h-1 w-10 overflow-hidden rounded-full bg-raised">
              <span
                className={`block h-full ${tone.bar}`}
                style={{ width: `${Math.max(Math.round(confidence * 100), 2)}%` }}
              />
            </span>
          </span>
        )}
      </div>
    </div>
  );
}

// Selectable, because the whole point of showing the query is that someone can run it.
function Query({ label, value }) {
  return (
    <div className="mt-1.5">
      <span className="meta">{label}</span>
      <pre className="mono mt-0.5 overflow-x-auto rounded-[var(--radius-control)] bg-sunken px-2 py-1.5 text-xs text-muted select-all">
        {value}
      </pre>
    </div>
  );
}
