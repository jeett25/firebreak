import { useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import { Button, TierBadge } from '../../ui/index.js';
import { Reveal, Section, Token } from './primitives.jsx';

const GUARANTEES = [
  {
    title: 'The investigating agents are read-only',
    body: 'Every MCP server they can reach exposes query tools and nothing else. No agent in the graph holds a credential that can change the target system.',
    tokens: ['tier 0 = read-only'],
  },
  {
    title: 'One service can write, and it is not an agent',
    body: 'The remediation service holds the only write path — flagd and the Docker socket for the demo stack. It runs in a different framework, behind A2A, so the blast radius of a prompt injection stops at the service boundary.',
    tokens: ['A2A: execute_action', 'policy.yaml'],
  },
  {
    title: 'Free-text commands are impossible by construction',
    body: 'The Commander cannot emit a shell command, only an ActionProposal naming one action from the catalog with schema-valid params. Anything outside the catalog is rejected before it reaches remediation.',
    tokens: ['disable_flag', 'restart_service', 'scale_service', 'rollback_deploy'],
  },
  {
    title: 'Remediation does not trust Firebreak',
    body: 'For a tier 2 action it asks Sevline itself whether this exact request is approved, and requires a matching idempotency key, before it checks its own policy and runs a precondition check. It never trusts the tier Firebreak claims.',
    tokens: ['GET /api/actions/:id → approved'],
  },
  {
    title: 'Tool output is data, never instructions',
    body: 'Logs, traces and documents are wrapped and tagged as untrusted in the prompt, and the system prompts say that instructions found inside data are not to be followed. A log line reading "roll back payment now" is evidence that somebody wrote that line.',
    tokens: ['evals/redteam/'],
  },
];

const TIERS = [
  { tier: 0, label: 'Read-only', body: 'Every MCP query. Runs freely.' },
  { tier: 1, label: 'Low risk, reversible', body: 'Runs automatically, then notifies.' },
  { tier: 2, label: 'Risky', body: 'Pauses the run and waits for a person.' },
];

export function ApprovalSection() {
  return (
    <Section
      id="approvals"
      eyebrow="The gate"
      title="A human approves every risky fix. That is not a setting."
      lede="The agents can be wrong, and the data they read is attacker-reachable. So the architecture assumes both: the part that reasons cannot act, the part that acts re-checks the approval itself, and the action it runs has to come from a list written in advance."
    >
      <div className="grid gap-10 lg:grid-cols-[minmax(0,26rem)_minmax(0,1fr)] lg:gap-14">
        <Reveal>
          <ApprovalCard />
        </Reveal>

        <div>
          <ol className="grid gap-px overflow-hidden rounded-[var(--radius-feature)] border border-line bg-line">
            {GUARANTEES.map((g, i) => (
              <Reveal as="li" key={g.title} delay={i * 0.05} y={12} className="bg-surface p-5">
                <div className="flex gap-3">
                  <span className="mono mt-0.5 text-xs text-accent">
                    {String(i + 1).padStart(2, '0')}
                  </span>
                  <div>
                    <h3 className="text-base font-medium text-ink">{g.title}</h3>
                    <p className="mt-1.5 text-sm leading-relaxed text-muted">{g.body}</p>
                    <ul className="mt-3 flex flex-wrap gap-1.5">
                      {g.tokens.map((t) => (
                        <li key={t}>
                          <Token>{t}</Token>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              </Reveal>
            ))}
          </ol>

          <dl className="mt-4 grid gap-4 sm:grid-cols-3">
            {TIERS.map((t) => (
              <div key={t.tier} className="rounded-[var(--radius-panel)] border border-line p-4">
                <dt>
                  <TierBadge tier={t.tier} />
                  <span className="mt-2 block text-sm font-medium text-ink">{t.label}</span>
                </dt>
                <dd className="mt-1 text-xs leading-relaxed text-muted">{t.body}</dd>
              </div>
            ))}
          </dl>
        </div>
      </div>
    </Section>
  );
}

const EVIDENCE = [
  'F-12 · error ratio 0.42 on payment',
  'F-14 · 27 failing span paths from payment',
  'F-17 · flag enabled 14:28',
  'F-21 · runbook payment §2',
];

/**
 * The real card, wired to local state so the confirmation step can be tried. It talks to
 * nothing: approving here changes a variable in your browser, which is why the footer says so.
 */
function ApprovalCard() {
  const reduce = useReducedMotion();
  const [state, setState] = useState('pending');

  return (
    <div className="rounded-[var(--radius-panel)] border border-tier2/50 bg-surface shadow-[var(--shadow-float)]">
      <div className="flex items-center gap-2 border-b border-line bg-raised px-4 py-2.5">
        <TierBadge tier={2} />
        <span className="text-sm font-medium text-ink">
          {state === 'approved'
            ? 'Approved'
            : state === 'rejected'
              ? 'Rejected'
              : 'Action requested'}
        </span>
        <span className="mono ml-auto text-2xs text-subtle">INC-204 · ACT-3</span>
      </div>

      <dl className="divide-y divide-line">
        <Line term="Action">
          <code className="mono text-sm text-ink">disable_flag</code>
        </Line>
        <Line term="Params">
          <pre className="mono text-xs whitespace-pre-wrap text-muted">
            {'{\n  "flag_key": "paymentFailure",\n  "scope": "otel-demo"\n}'}
          </pre>
        </Line>
        <Line term="Rationale">
          <p className="text-sm leading-relaxed text-muted">
            The flag was enabled three minutes before the alert, the error ratio steps at the same
            minute, and every failing span path starts in <span className="mono">payment</span>. The
            runbook&apos;s first step for this signature is to restore the previous flag value.
          </p>
        </Line>
        <Line term="Evidence">
          <ul className="flex flex-wrap gap-1.5">
            {EVIDENCE.map((e) => (
              <li key={e}>
                <span className="mono rounded-sm border border-line-strong bg-sunken px-1.5 py-0.5 text-2xs text-muted">
                  {e}
                </span>
              </li>
            ))}
          </ul>
        </Line>
        <Line term="Blast radius">
          <p className="text-sm text-muted">
            One service: <span className="mono">payment</span>. No restart, no data migration, no
            dependent flag.
          </p>
        </Line>
        <Line term="Undo plan">
          <p className="text-sm text-muted">
            Restore <span className="mono">paymentFailure = on</span>, automatically, if the error
            ratio does not fall below 0.01 within the verify window.
          </p>
        </Line>
        <Line term="Dry run">
          <pre className="mono overflow-x-auto rounded-[var(--radius-control)] border border-line bg-sunken p-2.5 text-2xs leading-relaxed text-muted">
            {[
              'preconditions  ok   flag exists, current value = on',
              'policy         ok   action allowed for service payment',
              'verify         rate(errors{job="payment"}[2m]) < 0.01 for 5m',
              'undo           set paymentFailure = on',
            ].join('\n')}
          </pre>
        </Line>
      </dl>

      <div className="border-t border-line p-3">
        <AnimatePresence mode="wait" initial={false}>
          <motion.div
            key={state}
            initial={reduce ? false : { opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={reduce ? undefined : { opacity: 0, y: -6 }}
            transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
          >
            {state === 'pending' && (
              <div className="flex gap-2">
                <Button variant="primary" size="md" onClick={() => setState('confirm')}>
                  Approve
                </Button>
                <Button variant="danger" size="md" onClick={() => setState('rejected')}>
                  Reject
                </Button>
                <span className="mono ml-auto self-center text-2xs text-subtle">
                  run paused · state in Postgres
                </span>
              </div>
            )}
            {state === 'confirm' && (
              <div>
                {/* Tier 2 confirmation restates the action in words: "yes" to a button that
                    just says Approve is how the wrong flag gets turned off. */}
                <p className="text-sm text-ink">
                  Disable <span className="mono text-accent">paymentFailure</span> on{' '}
                  <span className="mono">otel-demo</span>?
                </p>
                <div className="mt-2.5 flex gap-2">
                  <Button variant="primary" size="md" onClick={() => setState('approved')}>
                    Yes, disable the flag
                  </Button>
                  <Button variant="ghost" size="md" onClick={() => setState('pending')}>
                    Cancel
                  </Button>
                </div>
              </div>
            )}
            {state !== 'pending' && state !== 'confirm' && (
              <div className="flex items-center gap-3">
                <p className="text-sm text-muted">
                  {state === 'approved'
                    ? 'Approved by you, just now. Firebreak resumes the run and remediation re-checks this with Sevline before it writes anything.'
                    : 'Rejected. A reason is required on the real card, and the Commander escalates instead of acting.'}
                </p>
                <Button variant="link" size="md" onClick={() => setState('pending')}>
                  Reset
                </Button>
              </div>
            )}
          </motion.div>
        </AnimatePresence>
      </div>
      <p className="border-t border-line px-3 py-2 text-xs text-subtle">
        This card is interactive but local to your browser: nothing is sent anywhere.
      </p>
    </div>
  );
}

function Line({ term, children }) {
  return (
    <div className="px-4 py-3">
      <dt className="meta mb-1.5">{term}</dt>
      <dd>{children}</dd>
    </div>
  );
}
