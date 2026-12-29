import { useRef } from 'react';
import { motion, useReducedMotion, useScroll, useSpring, useTransform } from 'motion/react';
import { ApprovalMiniCard, IncidentMock } from './IncidentMock.jsx';
import { CONTAINER, CtaLink, Eyebrow, Reveal } from './primitives.jsx';

const FACTS = [
  { k: 'agents', v: 'read-only, over MCP' },
  { k: 'tier 2 action', v: 'pauses the run for a human' },
  { k: 'evaluated', v: 'against flagd ground truth' },
];

export function Hero() {
  const reduce = useReducedMotion();
  const ref = useRef(null);
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start start', 'end start'] });

  /* The panel starts turned away and squares up as you scroll into the page: depth that
     resolves instead of a tilt that just sits there. Spring-damped so a trackpad flick
     doesn't snap it. */
  const progress = useSpring(scrollYProgress, { stiffness: 90, damping: 24, mass: 0.4 });
  const rotateY = useTransform(progress, [0, 1], [-14, 2]);
  const rotateX = useTransform(progress, [0, 1], [7, -2]);
  const lift = useTransform(progress, [0, 1], [0, -40]);

  const tilt = reduce ? undefined : { rotateX, rotateY, y: lift, transformStyle: 'preserve-3d' };

  return (
    <div ref={ref} className="relative overflow-hidden">
      {/* Structural depth, not a blurred blob: a hairline grid that fades out downward. */}
      <GridBackdrop />

      <div
        className={`${CONTAINER} relative grid items-center gap-14 py-16 sm:py-20 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.08fr)] lg:gap-10 lg:py-28`}
      >
        <div>
          <Reveal>
            <Eyebrow>Multi-agent incident response</Eyebrow>
          </Reveal>
          <Reveal delay={0.06}>
            {/* The forced break sets the two halves of the claim on their own lines, which
                only works once the line is wide enough to hold one. On a phone the text
                wraps on its own, and the extra break just adds a ragged short line. */}
            <h1 className="mt-5 text-2xl leading-[1.05] font-semibold tracking-[-0.03em] text-balance sm:text-3xl lg:text-4xl">
              Agents diagnose the incident. <br className="hidden sm:inline" />
              <span className="text-accent">A human approves the fix.</span>
            </h1>
          </Reveal>
          <Reveal delay={0.12}>
            <p className="mt-6 max-w-[34rem] text-md leading-relaxed text-muted text-pretty">
              Firebreak takes the Alertmanager webhook, dedupes it into one incident, and fans a
              LangGraph commander out to specialist agents over MCP. They read metrics, traces,
              logs, recent changes and past postmortems, post every finding to Sevline&apos;s
              timeline, and rank root-cause hypotheses with the evidence attached. A fix is only
              ever <em className="not-italic text-ink">proposed</em> — from an allow-listed action
              catalog, executed by a separate service, after a person approves it.
            </p>
          </Reveal>
          <Reveal delay={0.18} className="mt-8 flex flex-wrap items-center gap-3">
            <CtaLink href="#how-it-works">See how it works</CtaLink>
            <CtaLink to="/login" variant="secondary">
              Sign in
            </CtaLink>
          </Reveal>
          <Reveal delay={0.24} as="dl" className="mt-10 grid gap-3 border-t border-line pt-6">
            {FACTS.map((f) => (
              <div key={f.k} className="flex items-baseline gap-3 text-sm">
                <dt className="mono w-[7.5rem] shrink-0 text-xs text-subtle">{f.k}</dt>
                <dd className="text-muted">{f.v}</dd>
              </div>
            ))}
          </Reveal>
        </div>

        <div className="relative" style={reduce ? undefined : { perspective: '1600px' }}>
          <motion.div
            style={tilt}
            initial={reduce ? false : { opacity: 0, y: 28 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.7, ease: [0.16, 1, 0.3, 1] }}
            className="relative"
          >
            <IncidentMock />
            {/* Floated forward in Z so the stack has real parallax when the panel turns. */}
            <div
              className="absolute -bottom-12 -left-16 hidden lg:block"
              style={{ transform: 'translateZ(80px)' }}
            >
              <ApprovalMiniCard />
            </div>
          </motion.div>
          <p className="mt-16 text-xs text-subtle lg:mt-20">
            Illustrative view of the incident page. Values are an example, not a recorded run.
          </p>
        </div>
      </div>
    </div>
  );
}

function GridBackdrop() {
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute inset-0 opacity-[0.55]"
      style={{
        backgroundImage:
          'linear-gradient(to right, var(--c-line) 1px, transparent 1px), linear-gradient(to bottom, var(--c-line) 1px, transparent 1px)',
        backgroundSize: '72px 72px',
        maskImage: 'radial-gradient(120% 80% at 20% 0%, #000 0%, transparent 70%)',
        WebkitMaskImage: 'radial-gradient(120% 80% at 20% 0%, #000 0%, transparent 70%)',
      }}
    />
  );
}
