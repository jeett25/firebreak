import { Link } from 'react-router';

// Duplicated from the app shell's mark rather than imported: /login is a lazy chunk and
// importing from shell/AppShell.jsx would pull cmdk and the Radix dialogs into it.
export function AuthMark() {
  return (
    <Link
      to="/"
      className="inline-flex items-center gap-2 rounded-[var(--radius-control)] text-md font-semibold tracking-tight text-ink"
    >
      <svg viewBox="0 0 20 20" className="size-5" aria-hidden fill="none">
        <path
          d="M10 1.5c0 2.6-3.2 3.6-3.2 6.6a3.2 3.2 0 0 0 6.4 0c0-1.2-.6-2-1.2-2.8"
          stroke="var(--c-accent)"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
        <path
          d="M2.5 13.5h4.2M13.3 13.5h4.2"
          stroke="var(--c-ink)"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
        <path
          d="M2.5 17h2.6M8.2 17h3.6M14.9 17h2.6"
          stroke="var(--c-muted)"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
      </svg>
      Firebreak
    </Link>
  );
}
