import { useId, useState } from 'react';
import { ChevronRight } from 'lucide-react';

/**
 * A titled section that folds away.
 *
 * The incident panel has two audiences at once: the responder who wants the answer and the
 * one who wants to audit how it was reached. Folding is what lets both read the same page
 * without either wading through the other's half. The summary line keeps a count or a
 * duration so a closed section still says whether it is worth opening.
 */
export function Disclosure({ title, summary, defaultOpen = false, children, className = '' }) {
  const [open, setOpen] = useState(defaultOpen);
  const bodyId = useId();

  return (
    <section className={className}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={bodyId}
        onClick={() => setOpen((v) => !v)}
        className="group flex w-full items-center gap-1.5 rounded-sm py-1 text-left transition-colors duration-(--duration-fast) ease-(--ease-out)"
      >
        <ChevronRight
          className={`size-3.5 shrink-0 text-subtle transition-transform duration-(--duration-fast) ease-(--ease-out) group-hover:text-muted ${
            open ? 'rotate-90' : ''
          }`}
          strokeWidth={1.5}
          aria-hidden
        />
        <span className="meta group-hover:text-muted">{title}</span>
        {summary && <span className="mono ml-auto text-2xs text-subtle">{summary}</span>}
      </button>
      {open && (
        <div id={bodyId} className="pt-2">
          {children}
        </div>
      )}
    </section>
  );
}
