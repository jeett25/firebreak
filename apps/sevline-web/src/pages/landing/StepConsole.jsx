import { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import cn from 'clsx';
import { STAGES, StageStyles } from './consoleStages.jsx';

/* The walkthrough, read as a console rather than a wall of cards: a rail of all ten steps
   grouped into four acts on the left, and one sticky stage on the right showing the
   artifact the active step produces.

   The active step follows the scroll position. It is driven by an IntersectionObserver
   with a thin band at the middle of the viewport — whichever step title crosses that band
   is the active one — because that is one browser-owned callback instead of a scroll
   handler running on every frame. Clicking a step sets it directly and centres it, which
   is also what keyboard users get for free, since every step is a real button. */

const ACTS = [
  { id: 'detect', name: 'Detect', range: '01 — 03', from: 0, to: 3 },
  { id: 'investigate', name: 'Investigate', range: '04 — 06', from: 3, to: 6 },
  { id: 'decide', name: 'Decide', range: '07 — 09', from: 6, to: 9 },
  { id: 'learn', name: 'Learn', range: '10', from: 9, to: 10 },
];

export function StepConsole({ steps }) {
  const reduce = useReducedMotion();
  const [active, setActive] = useState(0);
  const itemsRef = useRef([]);

  useEffect(() => {
    // Reduced motion gets no scroll-linked behaviour at all: the step changes only when
    // somebody clicks one.
    if (reduce || typeof IntersectionObserver === 'undefined') return undefined;
    const nodes = itemsRef.current.filter(Boolean);
    if (!nodes.length) return undefined;

    const observer = new IntersectionObserver(
      (entries) => {
        // The band is ~6% of the viewport tall, so normally one step is inside it. If a
        // fast scroll puts several in, the lowest one wins; if none is in, the previous
        // step stays active rather than flickering back to the first.
        let next = -1;
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          const index = Number(entry.target.dataset.step);
          if (index > next) next = index;
        }
        if (next >= 0) setActive(next);
      },
      { rootMargin: '-47% 0px -47% 0px', threshold: 0 },
    );
    nodes.forEach((node) => observer.observe(node));
    return () => observer.disconnect();
  }, [reduce]);

  const select = (index) => {
    setActive(index);
    itemsRef.current[index]?.scrollIntoView({
      block: 'center',
      behavior: reduce ? 'auto' : 'smooth',
    });
  };

  const Stage = STAGES[active];

  return (
    <div className="mt-12 sm:mt-14">
      <StageStyles />
      <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,24rem)] lg:gap-14">
        <ol className="min-w-0">
          {ACTS.map((act) => (
            <li key={act.id} className="mt-8 first:mt-0">
              <h3 className="flex items-center gap-3">
                <span className="meta text-muted">{act.name}</span>
                <span className="mono text-2xs text-subtle">{act.range}</span>
                <span className="h-px flex-1 bg-line" aria-hidden />
              </h3>

              <ol className="mt-2">
                {steps.slice(act.from, act.to).map((step, offset) => {
                  const index = act.from + offset;
                  const isActive = index === active;
                  return (
                    <li
                      key={step.n}
                      className={cn(
                        'border-l-2 pl-4 transition-colors duration-(--duration-base) ease-(--ease-out)',
                        isActive ? 'border-accent' : 'border-line',
                      )}
                    >
                      <button
                        type="button"
                        data-step={index}
                        ref={(node) => {
                          itemsRef.current[index] = node;
                        }}
                        onClick={() => select(index)}
                        aria-expanded={isActive}
                        className="group flex w-full items-baseline gap-3 py-2.5 text-left"
                      >
                        <span
                          className={cn(
                            'mono text-xs transition-colors duration-(--duration-base)',
                            isActive ? 'text-accent' : 'text-subtle',
                          )}
                        >
                          {step.n.padStart(2, '0')}
                        </span>
                        <span
                          className={cn(
                            'text-base font-medium transition-colors duration-(--duration-base)',
                            isActive ? 'text-ink' : 'text-muted group-hover:text-ink',
                          )}
                        >
                          {step.title}
                        </span>
                      </button>

                      {isActive && <StepBody reduce={reduce} step={step} index={index} />}
                    </li>
                  );
                })}
              </ol>
            </li>
          ))}
        </ol>

        {/* Decorative: every fact is in the rail. It sticks beside the rail on wide
            screens; on narrow ones it is rendered inline under the active step instead. */}
        <div className="hidden lg:block">
          <div className="sticky top-24" aria-hidden>
            {reduce ? (
              <Stage />
            ) : (
              <AnimatePresence mode="wait" initial={false}>
                <motion.div
                  key={active}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -6 }}
                  transition={{ duration: 0.28, ease: [0.16, 1, 0.3, 1] }}
                >
                  <Stage />
                </motion.div>
              </AnimatePresence>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

/** The expanded half of a step: the prose, the call it makes, and the phone-width stage. */
function StepBody({ step, index, reduce }) {
  const Stage = STAGES[index];
  const body = (
    <>
      <p className="max-w-[44rem] text-sm leading-relaxed text-muted">{step.body}</p>
      <p className="mono mt-3 text-2xs text-accent/90">{step.code}</p>
      <div className="mt-4 lg:hidden" aria-hidden>
        <Stage />
      </div>
    </>
  );
  if (reduce) return <div className="pb-5">{body}</div>;
  return (
    <motion.div
      className="overflow-hidden"
      initial={{ opacity: 0, y: -4 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.28, ease: [0.16, 1, 0.3, 1] }}
    >
      <div className="pb-5">{body}</div>
    </motion.div>
  );
}
