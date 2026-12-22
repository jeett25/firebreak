import { Link } from 'react-router';
import { Flame } from '../../shell/AppShell.jsx';
import { CONTAINER } from './primitives.jsx';

export function LandingFooter() {
  return (
    <footer className="border-t border-line bg-sunken py-12">
      <div
        className={`${CONTAINER} flex flex-col gap-6 sm:flex-row sm:items-end sm:justify-between`}
      >
        <div>
          <p className="flex items-center gap-2 text-base font-semibold text-ink">
            <Flame className="size-5" />
            Firebreak
          </p>
          <p className="mt-3 max-w-[34rem] text-sm leading-relaxed text-muted">
            A firebreak is a gap cut in advance so a fire has somewhere to stop. The approval gate
            is this system&apos;s.
          </p>
          <p className="mt-4 text-xs leading-relaxed text-subtle">
            Under active development, against the OpenTelemetry Demo. The agents, the remediation
            service and the eval suite are being built in sequence, and no results have been
            published yet. Sevline, the incident tracker underneath it, works on its own whether or
            not Firebreak is running.
          </p>
        </div>
        <Link
          to="/login"
          className="text-sm text-accent underline-offset-4 hover:underline sm:shrink-0"
        >
          Sign in to Sevline
        </Link>
      </div>
    </footer>
  );
}
