import { useRef, useState } from 'react';
import {
  AnimatePresence,
  motion,
  useMotionValueEvent,
  useReducedMotion,
  useScroll,
} from 'motion/react';
import cn from 'clsx';
import { STAGES, StageStyles } from './consoleStages.jsx';

/* The walkthrough, read as a console rather than a wall of cards: a rail of all ten steps
   grouped into four acts on the left, and one stage on the right showing the artifact the
   active step produces.

   Pacing is the whole problem here. The rail is only about one screen tall, so if the
   active step simply followed whichever title sat at the middle of the viewport, a single
   trackpad flick would burn through all ten. Instead the console is pinned against a
   deliberately tall scroll track: the track gives each step STEP_VH of scroll distance,
   the console sticks while you move through it, and the active step is that distance
   divided up. The cadence is then a number we control rather than a side effect of how
   tall the text happens to be. */

const ACTS = [
  { id: 'detect', name: 'Detect', range: '01 — 03', from: 0, to: 3 },
  { id: 'investigate', name: 'Investigate', range: '04 — 06', from: 3, to: 6 },
  { id: 'decide', name: 'Decide', range: '07 — 09', from: 6, to: 9 },
  { id: 'learn', name: 'Learn', range: '10', from: 9, to: 10 },
];

// Scroll distance per step, as a share of the viewport. About three wheel notches on a
// laptop: enough that a step is readable before the next arrives, short enough that
// nobody feels held hostage by a marketing page.
const STEP_VH = 38;

// The pinned layout — and so the scroll track — exists only at `lg` and up. Checked at
// call time rather than stored, because it is only ever read inside an event handler.
const isPinned = () =>
  typeof window !== 'undefined' && window.matchMedia('(min-width: 64rem)').matches;

export function StepConsole({ steps }) {
  const reduce = useReducedMotion();
  const [active, setActive] = useState(0);
  const trackRef = useRef(null);

  // Progress through the track, 0 at the moment the console pins and 1 when it releases.
  const { scrollYProgress } = useScroll({
    target: trackRef,
    offset: ['start start', 'end end'],
  });

  // A motion-value subscription, not an effect that writes state on render: the callback
  // fires from the scroll, which is exactly where this state change belongs.
  useMotionValueEvent(scrollYProgress, 'change', (progress) => {
    // Below lg there is no track to measure against: the console is ordinary page flow,
    // and driving the step from its own short height is the twitchiness this layout
    // exists to avoid. There, a step changes only when somebody picks one.
    if (reduce || !isPinned()) return;
    const index = Math.min(steps.length - 1, Math.max(0, Math.floor(progress * steps.length)));
    setActive((current) => (current === index ? current : index));
  });

  // Clicking a step scrolls to the middle of that step's slice of the track, so the
  // pointer and the scroll never disagree about which step is current.
  const select = (index) => {
    setActive(index);
    const track = trackRef.current;
    if (!track || reduce || !isPinned()) return;
    const top = track.offsetTop;
    const usable = track.offsetHeight - window.innerHeight;
    if (usable <= 0) return;
    window.scrollTo({
      top: top + usable * ((index + 0.5) / steps.length),
      behavior: 'smooth',
    });
  };

  const Stage = STAGES[active];

  const console_ = (
    <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,32rem)] lg:gap-12">
      <ol className="min-w-0">
        {ACTS.map((act) => (
          <li key={act.id} className="mt-6 first:mt-0">
            <h3 className="flex items-center gap-3">
              <span className="meta text-muted">{act.name}</span>
              <span className="mono text-2xs text-subtle">{act.range}</span>
              <span className="h-px flex-1 bg-line" aria-hidden />
            </h3>

            <ol className="mt-1.5">
              {steps.slice(act.from, act.to).map((step, offset) => {
                const index = act.from + offset;
                const isActive = index === active;
                return (
                  <li key={step.n} className="relative border-l-2 border-line pl-4">
                    {/* One marker for the whole rail, not a border toggled per step:
                        shared layout means it slides from the previous step to this
                        one, so the eye follows the move instead of re-finding it. */}
                    {isActive &&
                      (reduce ? (
                        <span
                          className="absolute -left-0.5 inset-y-0 w-0.5 bg-accent"
                          aria-hidden
                        />
                      ) : (
                        <motion.span
                          layoutId="step-marker"
                          className="absolute -left-0.5 inset-y-0 w-0.5 rounded-full bg-accent"
                          transition={{ type: 'spring', stiffness: 420, damping: 38 }}
                          aria-hidden
                        />
                      ))}
                    <button
                      type="button"
                      onClick={() => select(index)}
                      aria-expanded={isActive}
                      className="group flex w-full items-baseline gap-3 py-2 text-left"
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

                    <AnimatePresence initial={false}>
                      {isActive && <StepBody reduce={reduce} step={step} index={index} />}
                    </AnimatePresence>
                  </li>
                );
              })}
            </ol>
          </li>
        ))}
      </ol>

      {/* Decorative: every fact is in the rail. Hidden on narrow screens, where each
          stage is rendered inline under its own step instead. */}
      <div className="hidden lg:block lg:min-h-[23rem]" aria-hidden>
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
  );

  // Reduced motion gets no track and no pinning: a plain list that responds to clicks.
  if (reduce) {
    return (
      <div className="mt-12 sm:mt-14">
        <StageStyles />
        {console_}
      </div>
    );
  }

  return (
    <div
      ref={trackRef}
      className="mt-12 sm:mt-14 lg:relative"
      style={{ '--track': `${steps.length * STEP_VH}vh` }}
    >
      <StageStyles />
      {/* The track is only as tall as the pinned behaviour needs, and only on the wide
          layout. Below lg the console is an ordinary block in the page flow. */}
      <div className="hidden lg:block lg:h-[var(--track)]" aria-hidden />
      <div className="lg:absolute lg:inset-x-0 lg:top-0 lg:h-full">
        <div className="lg:sticky lg:top-20 lg:flex lg:min-h-[calc(100vh-5rem)] lg:items-center">
          <div className="w-full">{console_}</div>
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
      <p className="mono mt-2.5 text-2xs text-accent/90">{step.code}</p>
      <div className="mt-4 lg:hidden" aria-hidden>
        <Stage />
      </div>
    </>
  );
  if (reduce) return <div className="pb-4">{body}</div>;
  return (
    <motion.div
      className="overflow-hidden"
      initial={{ height: 0, opacity: 0 }}
      animate={{ height: 'auto', opacity: 1 }}
      exit={{ height: 0, opacity: 0 }}
      transition={{
        height: { duration: 0.32, ease: [0.16, 1, 0.3, 1] },
        opacity: { duration: 0.22, ease: [0.16, 1, 0.3, 1] },
      }}
    >
      <div className="pb-4">{body}</div>
    </motion.div>
  );
}
