import { motion, useReducedMotion } from 'motion/react';
import { Section } from './primitives.jsx';

/* Hand-drawn glyphs. The brief bans emoji and stock iconography, and these six need to read
   as the *shape of the data* (a spike, a span tree, log lines) rather than as generic icons. */
const S = { fill: 'none', strokeWidth: 1.5, strokeLinecap: 'round', strokeLinejoin: 'round' };

function Spike() {
  return (
    <svg viewBox="0 0 28 20" className="h-5 w-7 stroke-sev2" aria-hidden {...S}>
      <path d="M1 16h6l3-2 3 1 2-12 3 13h6" />
    </svg>
  );
}
function Spans() {
  return (
    <svg viewBox="0 0 28 20" className="h-5 w-7 stroke-current" aria-hidden {...S}>
      <path d="M2 4h20M5 9h14M8 14h7" />
      <path d="M15 14h4" className="stroke-sev1" />
    </svg>
  );
}
function Lines() {
  return (
    <svg viewBox="0 0 28 20" className="h-5 w-7 stroke-current" aria-hidden {...S}>
      <path d="M2 4h18M2 9h23M2 14h12" />
      <circle cx="24" cy="14" r="2" className="stroke-sev1" />
    </svg>
  );
}
function Commits() {
  return (
    <svg viewBox="0 0 28 20" className="h-5 w-7 stroke-current" aria-hidden {...S}>
      <path d="M2 10h24" />
      <circle cx="7" cy="10" r="2.5" />
      <circle cx="15" cy="10" r="2.5" />
      <circle cx="23" cy="10" r="2.5" className="stroke-accent" />
    </svg>
  );
}
function Toggle() {
  return (
    <svg viewBox="0 0 28 20" className="h-5 w-7 stroke-current" aria-hidden {...S}>
      <rect x="3" y="5" width="22" height="10" rx="5" />
      <circle cx="19" cy="10" r="2.6" className="fill-accent stroke-accent" />
    </svg>
  );
}
function Doc() {
  return (
    <svg viewBox="0 0 28 20" className="h-5 w-7 stroke-current" aria-hidden {...S}>
      <path d="M8 2h9l4 4v12H8z" />
      <path d="M11 9h7M11 13h5" />
    </svg>
  );
}

const SOURCES = [
  {
    icon: Spike,
    title: 'Metrics',
    where: 'Prometheus',
    note: 'Which service actually broke, and when the curve stepped.',
    drift: { x: -46, y: -18, rotate: -3 },
  },
  {
    icon: Spans,
    title: 'Traces',
    where: 'Jaeger',
    note: 'Where the failing span path starts, upstream of the symptom.',
    drift: { x: 0, y: -34, rotate: 2 },
  },
  {
    icon: Lines,
    title: 'Logs',
    where: 'OpenSearch',
    note: 'The error text, and how many services are repeating it.',
    drift: { x: 48, y: -16, rotate: 3 },
  },
  {
    icon: Commits,
    title: 'Deploy history',
    where: 'change log',
    note: 'What shipped in the twenty minutes before the alert.',
    drift: { x: -40, y: 26, rotate: 3 },
  },
  {
    icon: Toggle,
    title: 'Feature flags',
    where: 'flagd',
    note: 'A flag flipped by someone who is not in the incident channel.',
    drift: { x: 4, y: 36, rotate: -2 },
  },
  {
    icon: Doc,
    title: 'Past postmortems',
    where: 'runbooks',
    note: 'The time this happened before, and what fixed it then.',
    drift: { x: 44, y: 22, rotate: -3 },
  },
];

export function ProblemSection() {
  const reduce = useReducedMotion();

  return (
    <Section
      id="problem"
      eyebrow="The problem"
      title="On call, the slow part is not the fix. It is working out which fix."
      lede="Most production incidents end in something simple: turn a flag off, roll a deploy back, restart a stateless service, scale a pool. Getting there means stitching six sources together by hand, at 2am, while the page keeps firing."
    >
      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {SOURCES.map((s, i) => {
          const Icon = s.icon;
          return (
            <motion.li
              key={s.title}
              className="group rounded-[var(--radius-feature)] border border-line bg-surface p-4 transition-colors duration-(--duration-base) ease-(--ease-out) hover:border-line-strong"
              initial={reduce ? false : { opacity: 0, ...s.drift }}
              whileInView={{ opacity: 1, x: 0, y: 0, rotate: 0 }}
              viewport={{ once: true, margin: '-10%' }}
              transition={{
                duration: 0.7,
                delay: i * 0.05,
                ease: [0.16, 1, 0.3, 1],
              }}
            >
              <div className="flex items-center gap-2.5 text-subtle">
                <Icon />
                <span className="text-base font-medium text-ink">{s.title}</span>
                <span className="mono ml-auto text-2xs text-subtle">{s.where}</span>
              </div>
              <p className="mt-2.5 text-sm leading-relaxed text-muted">{s.note}</p>
            </motion.li>
          );
        })}
      </ul>

      <div className="mt-8 flex flex-col gap-3 border-t border-line pt-6 sm:flex-row sm:items-baseline sm:gap-8">
        <p className="text-base text-ink">
          Firebreak reads all six in parallel and writes what it finds, with the query it ran, onto
          the incident timeline.
        </p>
        <p className="mono shrink-0 text-xs text-subtle">
          one incident · four specialists · one commander
        </p>
      </div>
    </Section>
  );
}
