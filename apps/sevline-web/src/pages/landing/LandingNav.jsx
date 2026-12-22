import { Link } from 'react-router';
import { Flame } from '../../shell/AppShell.jsx';
import { CONTAINER, CtaLink } from './primitives.jsx';

const LINKS = [
  { href: '#problem', label: 'The problem' },
  { href: '#how-it-works', label: 'How it works' },
  { href: '#agents', label: 'Agents' },
  { href: '#approvals', label: 'Approvals' },
  { href: '#evals', label: 'Evals' },
];

export function LandingNav() {
  return (
    <header className="sticky top-0 z-50 border-b border-line bg-canvas/80 backdrop-blur-md">
      <div className={`${CONTAINER} flex h-14 items-center gap-6`}>
        <Link
          to="/"
          className="flex shrink-0 items-center gap-2 text-base font-semibold tracking-[-0.01em] text-ink"
        >
          <Flame className="size-5" />
          Firebreak
          <span className="mono ml-1 hidden rounded-sm border border-line-strong px-1 py-px text-2xs text-subtle sm:inline">
            preview
          </span>
        </Link>

        <nav aria-label="Sections" className="hidden flex-1 items-center gap-1 md:flex">
          {LINKS.map((link) => (
            <a
              key={link.href}
              href={link.href}
              className="rounded-[var(--radius-control)] px-2.5 py-1.5 text-sm text-muted transition-colors duration-(--duration-fast) ease-(--ease-out) hover:bg-raised hover:text-ink"
            >
              {link.label}
            </a>
          ))}
        </nav>

        <div className="ml-auto flex items-center gap-2 md:ml-0">
          <CtaLink to="/login" size="sm">
            Sign in
          </CtaLink>
        </div>
      </div>
    </header>
  );
}
