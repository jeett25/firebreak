const fmtNumber = (n) =>
  Math.abs(n) >= 1000 || (n !== 0 && Math.abs(n) < 0.001) ? n.toExponential(2) : String(n);

/**
 * A bar strip rather than a line: nine points at 2m resolution is too few for a line to
 * say anything a line couldn't fake by interpolating. Drawn inline because the real
 * metric charts (uPlot) arrive in a later session and a preview should not pull a chart
 * library into the incident chunk.
 */
function BarStrip({ points }) {
  const max = Math.max(...points, Number.EPSILON);
  const w = 3;
  const gap = 1.6;
  const h = 24;
  return (
    <svg
      viewBox={`0 0 ${points.length * (w + gap)} ${h}`}
      className="h-6 w-28 shrink-0 text-line-strong"
      preserveAspectRatio="none"
      aria-hidden
    >
      {points.map((p, i) => {
        const barH = Math.max((p / max) * h, p > 0 ? 1 : 0.5);
        return (
          <rect
            key={i}
            x={i * (w + gap)}
            y={h - barH}
            width={w}
            height={barH}
            className={i === points.length - 1 ? 'fill-ink' : 'fill-current'}
          />
        );
      })}
    </svg>
  );
}

function Series({ result }) {
  const { points, unit } = result;
  const peak = Math.max(...points);
  return (
    <div className="flex items-end gap-3">
      <BarStrip points={points} />
      <dl className="mono flex gap-3 text-2xs text-muted">
        <div>
          <dt className="text-subtle">first</dt>
          <dd className="text-ink">{fmtNumber(points[0])}</dd>
        </div>
        <div>
          <dt className="text-subtle">last</dt>
          <dd className="text-ink">{fmtNumber(points.at(-1))}</dd>
        </div>
        <div>
          <dt className="text-subtle">peak</dt>
          <dd className="text-ink">{fmtNumber(peak)}</dd>
        </div>
        {unit && (
          <div>
            <dt className="text-subtle">unit</dt>
            <dd className="text-ink">{unit}</dd>
          </div>
        )}
      </dl>
    </div>
  );
}

function Scalar({ result }) {
  return (
    <p className="mono text-md text-ink">
      {fmtNumber(result.value)}
      {result.unit && <span className="ml-1 text-sm text-muted">{result.unit}</span>}
    </p>
  );
}

// The stream sends a table's shape and row count, not its rows: fifty trace ids are not a
// preview. The columns are what tells the reader whether the right query ran.
function TableShape({ result }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {result.columns.map((c) => (
        <span
          key={c}
          className="mono rounded-sm border border-line bg-sunken px-1.5 py-px text-2xs text-muted"
        >
          {c}
        </span>
      ))}
      <span className="mono text-2xs text-subtle">{result.rowCount} rows</span>
    </div>
  );
}

function Logs({ result }) {
  return (
    <ul className="space-y-0.5">
      {result.lines.map((line, i) => (
        <li
          key={i}
          className="mono truncate text-2xs leading-relaxed text-muted"
          title={line}
          dir="ltr"
        >
          {line}
        </li>
      ))}
    </ul>
  );
}

function Json({ result }) {
  return (
    <pre className="mono overflow-x-auto rounded-[var(--radius-control)] bg-sunken p-2 text-2xs leading-relaxed text-muted select-text">
      {JSON.stringify(result.value, null, 2)}
    </pre>
  );
}

function Citations({ result }) {
  return (
    <ul className="space-y-2">
      {result.items.map((item) => (
        <li key={item.source} className="border-l border-line pl-2">
          <div className="flex items-baseline justify-between gap-2">
            <span className="mono text-2xs break-all text-ink">{item.source}</span>
            <span className="mono text-2xs text-subtle">{item.score.toFixed(2)}</span>
          </div>
          <p className="mt-0.5 text-xs text-muted">{item.excerpt}</p>
        </li>
      ))}
    </ul>
  );
}

const SHAPES = {
  series: Series,
  scalar: Scalar,
  table: TableShape,
  logs: Logs,
  json: Json,
  citations: Citations,
};

export function ResultPreview({ result }) {
  if (!result) return null;
  const Shape = SHAPES[result.kind];
  return (
    <div className="space-y-1.5">
      <div className="meta">{result.kind}</div>
      {Shape ? (
        <Shape result={result} />
      ) : (
        <pre className="mono text-2xs text-muted">{JSON.stringify(result, null, 2)}</pre>
      )}
      {result.note && <p className="text-xs text-muted">{result.note}</p>}
    </div>
  );
}
