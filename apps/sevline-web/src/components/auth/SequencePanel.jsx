// One real incident, condensed: alert → agents → a human decision. It is static on
// purpose; a fake live stream on a sign-in page would be a lie about the system's state.
const STEPS = [
  { at: '02:14:07', channel: 'alert', text: 'HighErrorRate firing', tone: 'text-sev2' },
  { at: '02:14:09', channel: 'firebreak', text: 'Investigation opened · 4 agents' },
  { at: '02:14:31', channel: 'logs', text: '3,812 matches · ERR_POOL_EXHAUSTED' },
  { at: '02:15:02', channel: 'traces', text: 'p99 1.8s → 14.2s on db.checkout' },
  { at: '02:15:40', channel: 'hypothesis', text: 'Pool starved after deploy 9f21c4' },
];

export function SequencePanel() {
  return (
    <section
      aria-label="How Firebreak handles an alert"
      className="hidden min-w-0 flex-col justify-center border-l border-line bg-surface px-10 py-12 lg:flex xl:px-14"
    >
      <div className="mx-auto w-full max-w-md">
        <p className="meta">Incident response</p>
        <p className="mt-3 text-md leading-relaxed text-muted">
          Firebreak&apos;s agents read the logs, traces and metrics behind an alert, name a root
          cause with evidence, and propose one fix.{' '}
          <span className="text-ink">Nothing runs until a human approves it.</span>
        </p>

        <div className="relative mt-9">
          {/* The rail is the spine of the sequence; it stops short of the approval card so
              the agent run reads as finished and the decision as separate. */}
          <div aria-hidden className="absolute top-1.5 bottom-0 left-[3px] w-px bg-line" />
          <ol className="space-y-3.5">
            {STEPS.map((step, i) => (
              <li
                key={step.at}
                className="relative flex animate-[slide-up-in_var(--duration-slow)_var(--ease-out)_both] items-baseline gap-3 pl-5"
                style={{ animationDelay: `${60 + i * 70}ms` }}
              >
                <span
                  aria-hidden
                  className="absolute left-0 mt-1.5 size-[7px] rounded-[1px] border border-line-strong bg-raised"
                />
                <span className="mono shrink-0 text-xs text-subtle">{step.at}</span>
                <span className="mono w-[4.75rem] shrink-0 text-xs text-muted">{step.channel}</span>
                <span className={`min-w-0 text-sm ${step.tone ?? 'text-ink'}`}>{step.text}</span>
              </li>
            ))}
          </ol>

          <div
            className="mt-5 ml-5 animate-[slide-up-in_var(--duration-slow)_var(--ease-out)_both] rounded-[var(--radius-panel)] border border-line-strong bg-sunken"
            style={{ animationDelay: '480ms' }}
          >
            <div className="flex items-center justify-between border-b border-line px-3.5 py-2">
              <span className="meta">Approval required</span>
              <span className="mono text-2xs text-tier1">tier 1</span>
            </div>
            <div className="px-3.5 py-3">
              <p className="mono text-sm text-ink">rollback deploy 9f21c4</p>
              <p className="mt-1.5 text-xs text-muted">
                checkout-api · reversible · blast radius 1 service
              </p>
            </div>
            <div className="flex items-center gap-2 border-t border-line px-3.5 py-2">
              <span className="rounded-[var(--radius-control)] bg-accent px-2 py-0.5 text-2xs font-medium text-accent-ink">
                Approve
              </span>
              <span className="rounded-[var(--radius-control)] border border-line-strong px-2 py-0.5 text-2xs font-medium text-muted">
                Reject
              </span>
              <span className="ml-auto text-2xs text-subtle">waiting on a human</span>
            </div>
          </div>
        </div>

        <p className="mt-9 border-t border-line pt-4 text-xs text-subtle">
          Sevline is the system of record. Agents read; only the remediation service writes, and
          only from an allow-listed catalogue.
        </p>
      </div>
    </section>
  );
}
