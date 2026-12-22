import { Badge } from '../../ui/Badge.jsx';

const KIND_LABEL = { hypothesis: 'Hypothesis', evidence: 'Evidence', status: 'Status' };

/**
 * An `agent_finding` event's structured payload. The finding's own id is put on the DOM
 * node so the approval card's evidence chips and the investigation panel can scroll to it.
 */
export function FindingBody({ finding, onEvidenceClick }) {
  const confidence = typeof finding.confidence === 'number' ? finding.confidence : null;

  return (
    <div
      id={`finding-${finding.findingId}`}
      // scroll-margin, so landing here from an evidence chip does not tuck the row under
      // the sticky top bar.
      className="mt-1.5 scroll-mt-20 rounded-[var(--radius-control)] border border-line bg-surface/60 p-2.5"
    >
      <div className="flex flex-wrap items-center gap-2">
        <Badge className="border-accent/30 text-accent/80">
          {KIND_LABEL[finding.kind] ?? finding.kind}
        </Badge>
        <span className="mono text-xs text-subtle">{finding.agent}</span>
        {confidence !== null && (
          // Confidence is given as text as well as a bar: colour and width are never the
          // only signal (DESIGN.md §5).
          <span className="ml-auto flex items-center gap-1.5">
            <span className="mono text-xs text-muted">{Math.round(confidence * 100)}%</span>
            <span aria-hidden className="h-1 w-12 overflow-hidden rounded-full bg-raised">
              <span
                className={`block h-full ${confidence >= 0.75 ? 'bg-st-resolved' : confidence >= 0.5 ? 'bg-sev3' : 'bg-sev2'}`}
                style={{ width: `${Math.round(confidence * 100)}%` }}
              />
            </span>
          </span>
        )}
      </div>

      <p className="mt-1.5 text-sm font-medium text-ink">{finding.title}</p>
      {finding.body && (
        <p className="mt-1 max-w-prose text-sm whitespace-pre-wrap text-muted">{finding.body}</p>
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
        <ul className="mt-1.5 flex flex-wrap gap-1.5">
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
