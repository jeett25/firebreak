import cn from 'clsx';

const paramValue = (value) =>
  typeof value === 'string' ? value : (JSON.stringify(value, null, 0) ?? 'null');

/**
 * The action type and its params: the literal thing that will run against production.
 * It is the loudest content on the card and the same block is repeated inside the
 * confirmation dialog, so a responder approves a named action rather than an "are you
 * sure". Params come from a schema-validated catalog call, never free text, but they
 * are still rendered as text only — never as markup (PROJECT.md §8.5).
 */
export function ActionSummary({ action, size = 'md' }) {
  const params = Object.entries(action.params ?? {});
  return (
    <div>
      <p
        className={cn(
          'mono font-semibold break-all text-ink',
          size === 'lg' ? 'text-lg' : 'text-md',
        )}
      >
        {action.actionType}
      </p>
      {params.length > 0 ? (
        <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 border-l border-line-strong pl-3">
          {params.map(([key, value]) => (
            <div key={key} className="contents">
              <dt className="mono text-sm text-muted">{key}</dt>
              <dd className="mono text-sm break-all text-ink">{paramValue(value)}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="mt-1 text-sm text-subtle">No parameters.</p>
      )}
    </div>
  );
}
