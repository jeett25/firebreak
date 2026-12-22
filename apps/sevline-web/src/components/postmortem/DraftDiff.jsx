import { diffWords } from 'diff';
import { formatDateTime } from '../../lib/format.js';

const FIELDS = [
  ['summary', 'Summary'],
  ['rootCause', 'Root cause'],
  ['impact', 'Impact'],
];

const text = (value) => (value ?? '').trim();

const hasAny = (doc) => FIELDS.some(([key]) => text(doc?.[key]));

/**
 * Word-level diff of one field. Additions are underlined and removals struck through,
 * each with its own marker and a count in the heading, so the change is readable
 * without seeing the colour at all (DESIGN.md §5).
 */
function FieldDiff({ label, draftText, humanText }) {
  if (draftText === humanText) {
    return (
      <div>
        <h4 className="meta mb-1">{label}</h4>
        <p className="text-sm text-subtle">Identical to the draft.</p>
      </div>
    );
  }

  const parts = diffWords(draftText, humanText);
  const added = parts.filter((p) => p.added).length;
  const removed = parts.filter((p) => p.removed).length;

  return (
    <div>
      <h4 className="meta mb-1">
        {label}
        <span className="ml-2 lowercase">
          {added} added, {removed} removed
        </span>
      </h4>
      {/* The draft is model-written text (PROJECT.md §8.5): every part below is rendered
          as a string, so nothing inside it can become markup. */}
      <p className="max-w-prose text-sm leading-relaxed whitespace-pre-wrap">
        {parts.map((part, i) => {
          if (part.added) {
            return (
              <ins
                key={i}
                className="bg-st-resolved/10 text-ink underline decoration-st-resolved decoration-2 underline-offset-2"
              >
                <span className="sr-only">added: </span>
                {part.value}
              </ins>
            );
          }
          if (part.removed) {
            return (
              <del key={i} className="text-muted line-through decoration-sev1 decoration-2">
                <span className="sr-only">removed: </span>
                {part.value}
              </del>
            );
          }
          return (
            <span key={i} className="text-ink/85">
              {part.value}
            </span>
          );
        })}
      </p>
    </div>
  );
}

function Legend() {
  return (
    <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
      <span>
        <ins className="underline decoration-st-resolved decoration-2 underline-offset-2">
          underlined
        </ins>{' '}
        = you added it
      </span>
      <span>
        <del className="line-through decoration-sev1 decoration-2">struck through</del> = you
        dropped it from the draft
      </span>
    </p>
  );
}

/**
 * The AI draft against the saved human version. The draft is the baseline: what you see
 * marked up is what a person changed about Firebreak's writeup, which is the thing a
 * reviewer wants to check.
 */
export function DraftDiff({ draft, postmortem }) {
  if (!draft) return null;

  const attribution = (
    <p className="text-xs text-subtle">
      Draft written by {draft.generatedBy || 'firebreak'}
      {draft.generatedAt && ` · ${formatDateTime(draft.generatedAt)}`}
    </p>
  );

  if (!hasAny(postmortem)) {
    return (
      <div className="grid gap-3 rounded-[var(--radius-panel)] border border-line bg-sunken/40 p-3">
        <div>
          <h3 className="text-sm font-semibold text-ink">Firebreak&rsquo;s draft</h3>
          <p className="mt-0.5 text-sm text-muted">
            Nothing has been written by a person yet, so there is nothing to compare: the whole
            draft below is new.
          </p>
        </div>
        {FIELDS.map(([key, label]) =>
          text(draft[key]) ? (
            <div key={key}>
              <h4 className="meta mb-1">{label}</h4>
              <p className="max-w-prose text-sm whitespace-pre-wrap text-ink/85">{draft[key]}</p>
            </div>
          ) : null,
        )}
        {attribution}
      </div>
    );
  }

  const identical = FIELDS.every(([key]) => text(draft[key]) === text(postmortem[key]));

  return (
    <div className="grid gap-3 rounded-[var(--radius-panel)] border border-line bg-sunken/40 p-3">
      <div>
        <h3 className="text-sm font-semibold text-ink">Draft compared with the saved version</h3>
        {identical ? (
          <p className="mt-0.5 text-sm text-muted">
            The saved postmortem matches the draft word for word.
          </p>
        ) : (
          <div className="mt-1.5">
            <Legend />
          </div>
        )}
      </div>
      {!identical &&
        FIELDS.map(([key, label]) => (
          <FieldDiff
            key={key}
            label={label}
            draftText={text(draft[key])}
            humanText={text(postmortem[key])}
          />
        ))}
      {attribution}
    </div>
  );
}
