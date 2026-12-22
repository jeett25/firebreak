// The owner and anyone evaluating Firebreak gets in through these. Seeded by the API,
// so they are real credentials, not a bypass: the form submits them like any other.
const DEMO = [
  { email: 'priya@sevline.dev', role: 'responder', can: 'approves actions' },
  { email: 'sam@sevline.dev', role: 'reporter', can: 'reports and comments' },
];

export const DEMO_PASSWORD = 'sevline-demo';

export function DemoAccounts({ onPick, disabled }) {
  return (
    <section className="rounded-[var(--radius-panel)] border border-line bg-sunken">
      <div className="flex items-baseline justify-between border-b border-line px-3 py-2">
        <span className="meta">Demo account</span>
        <span className="mono text-2xs text-subtle">password {DEMO_PASSWORD}</span>
      </div>
      <div className="divide-y divide-line">
        {DEMO.map((account) => (
          <button
            key={account.email}
            type="button"
            disabled={disabled}
            onClick={() => onPick(account.email)}
            className="flex w-full items-baseline gap-2.5 px-3 py-2 text-left transition-colors duration-(--duration-fast) ease-(--ease-out) hover:bg-raised disabled:pointer-events-none disabled:opacity-45"
          >
            <span className="mono min-w-0 truncate text-sm text-ink">{account.email}</span>
            <span className="ml-auto shrink-0 text-xs text-muted">{account.role}</span>
            <span className="hidden shrink-0 text-xs text-subtle sm:inline">· {account.can}</span>
          </button>
        ))}
      </div>
    </section>
  );
}
