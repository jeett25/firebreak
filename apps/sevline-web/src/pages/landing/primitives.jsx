import { motion, useReducedMotion } from 'motion/react';
import { Link } from 'react-router';
import cn from 'clsx';
import { Button } from '../../ui/Button.jsx';

/* Local to the landing page. The app's shared primitives (src/ui) are built for dense
   tool screens; these are the few display-scale pieces only `/` needs, kept here so the
   app bundle never pays for them. */

export const CONTAINER = 'mx-auto w-full max-w-[1140px] px-5 sm:px-8';

/**
 * Scroll-triggered entrance. `once` is deliberate: an element that re-animates every
 * time it passes the viewport turns a long page into a flickering mess.
 */
export function Reveal({ as = 'div', delay = 0, y = 18, className, children, ...rest }) {
  const reduce = useReducedMotion();
  const Tag = motion[as];
  if (reduce) {
    return (
      <Tag className={className} {...rest}>
        {children}
      </Tag>
    );
  }
  return (
    <Tag
      className={className}
      initial={{ opacity: 0, y }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: '-12% 0px -8% 0px' }}
      transition={{ duration: 0.55, delay, ease: [0.16, 1, 0.3, 1] }}
      {...rest}
    >
      {children}
    </Tag>
  );
}

export function Eyebrow({ children, className }) {
  return (
    <p className={cn('meta flex items-center gap-2 text-accent', className)}>
      <span className="h-px w-6 bg-accent/60" aria-hidden />
      {children}
    </p>
  );
}

/** A page section with its landmark, anchor target and heading block in one place. */
export function Section({ id, eyebrow, title, lede, children, className, bleed = false }) {
  return (
    <section id={id} className={cn('scroll-mt-16 border-t border-line py-20 sm:py-28', className)}>
      <div className={CONTAINER}>
        <Reveal className="max-w-[46rem]">
          {eyebrow && <Eyebrow>{eyebrow}</Eyebrow>}
          <h2 className="mt-4 text-2xl font-semibold tracking-[-0.02em] text-balance sm:text-3xl">
            {title}
          </h2>
          {lede && <p className="mt-4 text-md leading-relaxed text-muted text-pretty">{lede}</p>}
        </Reveal>
      </div>
      {bleed ? children : <div className={cn(CONTAINER, 'mt-12 sm:mt-16')}>{children}</div>}
    </section>
  );
}

/** A mono token: flag keys, PromQL, tool names, service names, ids. */
export function Token({ children, tone = 'default', className }) {
  return (
    <code
      className={cn(
        'mono rounded-sm border px-1.5 py-0.5 text-xs whitespace-nowrap',
        tone === 'accent'
          ? 'border-accent/40 bg-accent-soft text-accent'
          : 'border-line-strong bg-sunken text-muted',
        className,
      )}
    >
      {children}
    </code>
  );
}

/**
 * A call to action that stays a real link, so it can be middle-clicked and copied.
 * `href` is for in-page anchors, `to` for routes.
 */
export function CtaLink({ to, href, variant = 'primary', size = 'lg', className, children }) {
  return (
    <Button asChild variant={variant} size={size} className={className}>
      {href ? <a href={href}>{children}</a> : <Link to={to}>{children}</Link>}
    </Button>
  );
}

export function Panel({ className, children, ...rest }) {
  return (
    <div className={cn('panel', className)} {...rest}>
      {children}
    </div>
  );
}

/**
 * Landing-only keyframes. They live in a style element rather than index.css because the
 * brief forbids touching the shared token file, and because nothing in the app uses them.
 * Everything is wrapped in a no-preference query so reduced motion gets the static frame.
 */
export function LandingStyles() {
  return (
    <style>{`
@media (prefers-reduced-motion: no-preference) {
  @keyframes fb-type { from { width: 0 } to { width: 100% } }
  @keyframes fb-caret { 50% { opacity: 0 } }
  @keyframes fb-flow { from { offset-distance: 0% } to { offset-distance: 100% } }
  .fb-type {
    display: inline-block;
    overflow: hidden;
    white-space: nowrap;
    vertical-align: bottom;
    animation: fb-type 1.1s steps(34, end) both;
    animation-delay: 1.5s;
  }
  .fb-caret {
    animation: fb-caret 0.9s steps(1, end) 7 both;
    animation-delay: 2.6s;
  }
  /* Paused until the diagram is actually on screen: a loop running off-screen is
     wasted work and, on a laptop at 2am, wasted battery. */
  .fb-packet {
    offset-rotate: 0deg;
    animation: fb-flow 2.8s cubic-bezier(0.45, 0, 0.55, 1) infinite;
    animation-play-state: paused;
  }
  .fb-flow-on .fb-packet { animation-play-state: running }
}
@media (prefers-reduced-motion: reduce) {
  .fb-packet { display: none }
}
`}</style>
  );
}
