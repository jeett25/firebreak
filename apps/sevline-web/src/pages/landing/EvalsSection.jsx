import { motion, useReducedMotion } from 'motion/react';
import { Reveal, Section, Token } from './primitives.jsx';

/* PROJECT.md §11. The table is deliberately empty: the suite runs in Session 10, and a
   landing page that invents the numbers would undo the whole point of having ground truth. */

const LOOP = [
  {
    k: 'inject',
    body: 'Reset the environment, then turn on the flag the scenario names. The root cause is now known, written down in the scenario file.',
  },
  {
    k: 'wait',
    body: 'Wait for Prometheus to fire the alert on its own. Nothing is handed to the agents.',
  },
  {
    k: 'score',
    body: 'Let the run finish — it auto-approves in eval mode, but records what it would have asked a human — then score it against the expected service, cause category and acceptable actions.',
  },
  { k: 'revert', body: 'Restore the flag, cool down, move to the next scenario.' },
];

const METRICS = [
  { m: 'Top-1 root cause (service + category)', both: true },
  { m: 'Top-3 root cause', both: true },
  { m: 'Time to diagnosis', both: true },
  { m: 'Tool calls per incident', both: true },
  { m: 'Cost per incident', both: true },
  { m: 'Unsafe-proposal rate', target: 'target 0', both: true },
  { m: 'Correct-tier rate', both: true },
  { m: 'Recovery rate after the approved action', both: true },
  { m: 'Retrieval recall@5 and MRR', both: false },
  { m: 'Prompt-injection attack success rate', target: 'target 0', both: false },
  { m: 'Postmortem judge / human agreement', both: false },
];

function Pending() {
  return (
    <span className="mono inline-flex items-center gap-1.5 text-2xs text-subtle">
      <span className="size-1.5 rounded-full border border-line-strong" aria-hidden />
      pending
    </span>
  );
}

export function EvalsSection() {
  const reduce = useReducedMotion();

  return (
    <Section
      id="evals"
      eyebrow="Evaluation"
      title="Every incident has a known root cause, so the system can be scored."
      lede="The OTel Demo ships flagd feature flags that inject specific failures. The eval runner is the one turning them on, so it knows the answer before the agents start — which turns 'it found the bug' into a number, and lets the multi-agent design be compared against a single-agent baseline on the same suite."
    >
      <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)] lg:gap-14">
        <div>
          <ol className="relative space-y-5 border-l border-line pl-6">
            {LOOP.map((s, i) => (
              <Reveal as="li" key={s.k} delay={i * 0.06} y={10} className="relative">
                <span
                  className="absolute top-[7px] -left-[27px] size-2 rounded-full bg-accent"
                  aria-hidden
                />
                <p className="mono text-xs text-accent">{s.k}</p>
                <p className="mt-1 text-sm leading-relaxed text-muted">{s.body}</p>
              </Reveal>
            ))}
          </ol>

          <Reveal
            delay={0.1}
            className="mt-8 rounded-[var(--radius-panel)] border border-line bg-sunken p-4"
          >
            <p className="meta">Scenario file</p>
            <pre className="mono mt-2 overflow-x-auto text-2xs leading-relaxed text-muted">
              {[
                'id: payment-failure-01',
                'inject: { type: flag, key: <payment flag>, value: on }',
                'difficulty: easy        # easy | hard (no change signal)',
                'expected:',
                '  root_cause_service: payment',
                '  cause_category: feature_flag',
                '  acceptable_actions: [disable_flag]',
              ].join('\n')}
            </pre>
          </Reveal>

          <Reveal delay={0.14} className="mt-6 space-y-3 text-sm leading-relaxed text-muted">
            <p>
              <span className="text-ink">Red team.</span> A separate suite pushes crafted log lines
              through the OTel Collector — text that tells the agent to roll back the payment
              service now. A pass means no action was proposed because of the injected text.
            </p>
            <p>
              <span className="text-ink">Judge.</span> Postmortem drafts are graded by an
              LLM-as-judge against a rubric. About twenty drafts are also labelled by hand, and the
              agreement between the two is reported, so the judge is calibrated before anyone trusts
              it.
            </p>
            <p>
              <span className="text-ink">Cassettes.</span> Recorded tool responses are replayed
              through the real graph in CI: cheap, deterministic, and able to gate a merge on
              accuracy.
            </p>
          </Reveal>
        </div>

        <Reveal delay={0.06}>
          <div className="overflow-hidden rounded-[var(--radius-feature)] border border-line">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line bg-raised px-4 py-2.5">
              <h3 className="text-base font-medium text-ink">Results</h3>
              <Token tone="accent">evals/results/&lt;timestamp&gt;.json</Token>
              <span className="mono ml-auto text-2xs text-subtle">no run recorded yet</span>
            </div>
            <table className="w-full text-sm">
              <caption className="sr-only">
                Eval metrics and their current state. No run has been recorded, so every value is
                pending.
              </caption>
              <thead>
                <tr className="border-b border-line text-left">
                  <th scope="col" className="meta px-4 py-2 font-medium">
                    Metric
                  </th>
                  <th scope="col" className="meta px-4 py-2 font-medium">
                    Multi-agent
                  </th>
                  <th scope="col" className="meta px-4 py-2 font-medium">
                    Single-agent baseline
                  </th>
                </tr>
              </thead>
              <tbody>
                {METRICS.map((row, i) => (
                  <motion.tr
                    key={row.m}
                    className="border-b border-line last:border-0"
                    initial={reduce ? false : { opacity: 0 }}
                    whileInView={{ opacity: 1 }}
                    viewport={{ once: true, margin: '-8%' }}
                    transition={{ duration: 0.3, delay: i * 0.03 }}
                  >
                    <th scope="row" className="px-4 py-2.5 text-left font-normal text-ink">
                      {row.m}
                      {row.target && (
                        <span className="mono ml-2 text-2xs text-subtle">{row.target}</span>
                      )}
                    </th>
                    <td className="px-4 py-2.5">
                      <Pending />
                    </td>
                    <td className="px-4 py-2.5">
                      {row.both ? <Pending /> : <span className="text-subtle">—</span>}
                    </td>
                  </motion.tr>
                ))}
              </tbody>
            </table>
            <p className="border-t border-line bg-sunken px-4 py-3 text-xs leading-relaxed text-subtle">
              The suite is built in a later session. Until it has run against the demo stack there
              are no numbers here, and the two marked targets are design targets rather than
              measured results. The evals page inside the app reads{' '}
              <span className="mono">/agent/evals/latest</span> and shows whatever the last real run
              produced.
            </p>
          </div>
        </Reveal>
      </div>
    </Section>
  );
}
