import { ArrowLeft } from 'lucide-react';
import { Link } from 'react-router';
import { AuthMark } from '../components/auth/AuthMark.jsx';
import { SequencePanel } from '../components/auth/SequencePanel.jsx';

/**
 * The frame both auth pages share: the form on the left at a reading width, and the
 * sequence panel on the right. Below `lg` the panel is dropped rather than stacked —
 * on a phone the form is the whole job, and scrolling past a diagram to reach it isn't.
 */
export function AuthShell({ title, intro, children, footer }) {
  return (
    <div className="grid min-h-screen bg-canvas lg:grid-cols-[1.05fr_1fr]">
      <main className="flex min-w-0 flex-col px-5 py-6 sm:px-10">
        <div className="flex items-center justify-between gap-4">
          <AuthMark />
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 rounded-[var(--radius-control)] text-sm text-muted transition-colors duration-(--duration-fast) ease-(--ease-out) hover:text-ink"
          >
            <ArrowLeft className="size-3.5" strokeWidth={1.5} aria-hidden />
            Overview
          </Link>
        </div>

        <div className="mx-auto flex w-full max-w-[25rem] flex-1 flex-col justify-center py-12">
          <header className="animate-[slide-up-in_var(--duration-base)_var(--ease-out)_both]">
            <h1 className="text-xl font-semibold tracking-tight text-ink">{title}</h1>
            {intro && <p className="mt-2 text-base text-muted">{intro}</p>}
          </header>

          <div
            className="mt-7 animate-[slide-up-in_var(--duration-base)_var(--ease-out)_both]"
            style={{ animationDelay: '70ms' }}
          >
            {children}
          </div>

          {footer && (
            <div
              className="mt-7 animate-[slide-up-in_var(--duration-base)_var(--ease-out)_both] border-t border-line pt-5 text-sm text-muted"
              style={{ animationDelay: '130ms' }}
            >
              {footer}
            </div>
          )}
        </div>

        <p className="mx-auto w-full max-w-[25rem] text-2xs text-subtle">
          Sevline · incident tracker and system of record
        </p>
      </main>

      <SequencePanel />
    </div>
  );
}

// The cross-link between sign in and register, in one place so both pages read alike.
export function AuthSwitch({ to, prompt, action }) {
  return (
    <p>
      {prompt}{' '}
      <Link to={to} className="font-medium text-accent underline-offset-4 hover:underline">
        {action}
      </Link>
    </p>
  );
}
