import { ArchitectureDiagram } from './ArchitectureDiagram.jsx';
import { Reveal, Section } from './primitives.jsx';

/* The walkthrough from PROJECT.md §3, in order. The step numbers match the badges in the
   diagram above, so the picture and the prose can be read against each other. */
const STEPS = [
  {
    n: '1',
    title: 'Fault',
    body: 'The eval runner, or a person, turns on an OTel Demo flag that breaks the payment service. Checkouts start failing.',
    code: 'flagd: paymentFailure = on',
  },
  {
    n: '2',
    title: 'Alert',
    body: 'Prometheus evaluates the rule and Alertmanager POSTs a webhook to Firebreak.',
    code: 'POST /alerts/alertmanager',
  },
  {
    n: '3',
    title: 'Intake',
    body: 'The payload is validated onto a Redis Stream. A consumer group collapses every copy of one alert into a single incident, created in Sevline as the bot user with the fingerprint as the idempotency key.',
    code: 'redis: alerts · group by fingerprint',
  },
  {
    n: '4',
    title: 'Plan',
    body: 'The Incident Commander reads the alert and the service catalog and writes an investigation plan before any tool is called.',
    code: 'LangGraph: plan node',
  },
  {
    n: '5',
    title: 'Investigate, in parallel',
    body: 'Specialists run at the same time over read-only MCP servers: metrics, traces and logs, recent changes and flag history, runbooks and past postmortems. Each finding is posted to the timeline and streamed to the open incident page.',
    code: 'timeline: agent_finding · SSE',
  },
  {
    n: '6',
    title: 'Synthesise',
    body: 'The Commander ranks hypotheses, each carrying finding ids as evidence and a confidence level. When the evidence is thin it asks a specialist a follow-up or escalates with what it has. It does not guess.',
    code: 'hypotheses[] + evidence_refs[]',
  },
  {
    n: '7',
    title: 'Propose',
    body: 'It picks one action from the catalog and asks the remediation service for a dry run, which returns preconditions, blast radius and the undo plan. The request is posted to Sevline; a tier 2 action pauses the graph and checkpoints its state to Postgres.',
    code: 'A2A: dry_run_action → interrupt()',
  },
  {
    n: '8',
    title: 'Approve',
    body: 'A responder reads the approval card — action, params, evidence, risk, undo plan — and decides. Sevline records the decision atomically, writes a timeline event, and sends a signed webhook back to Firebreak.',
    code: 'POST /api/actions/:id/approve',
  },
  {
    n: '9',
    title: 'Execute and verify',
    body: 'Firebreak resumes the run. Remediation re-checks the approval with Sevline itself, checks its own policy, executes, then watches the recovery signal. If the service does not recover it runs the undo step and the Commander escalates.',
    code: 'verify window → undo_action',
  },
  {
    n: '10',
    title: 'Postmortem',
    body: 'The Postmortem agent drafts the timeline, root cause, impact and action items. A human edits and accepts it — a draft never satisfies Sevline\u2019s SEV1/SEV2 close rule — and accepted postmortems are indexed back into the knowledge base.',
    code: 'PostmortemDraft → RAG corpus',
  },
];

export function HowItWorks() {
  return (
    <Section
      id="how-it-works"
      eyebrow="How it works"
      title="One alert, ten steps, one gate a person controls."
      lede="Nothing here is a black box. Every arrow is an HTTP call you can watch in the logs, and every finding is written to Sevline's append-only timeline with the query that produced it."
    >
      <ArchitectureDiagram />

      <ol className="mt-12 grid gap-px overflow-hidden rounded-[var(--radius-feature)] border border-line bg-line sm:grid-cols-2 lg:grid-cols-3">
        {STEPS.map((s, i) => (
          <Reveal
            as="li"
            key={s.n}
            delay={(i % 3) * 0.06}
            y={12}
            className="group flex flex-col bg-surface p-5 transition-colors duration-(--duration-base) ease-(--ease-out) hover:bg-raised"
          >
            <div className="flex items-baseline gap-2.5">
              <span className="mono text-xs text-accent">{s.n.padStart(2, '0')}</span>
              <h3 className="text-base font-medium text-ink">{s.title}</h3>
            </div>
            <p className="mt-2 flex-1 text-sm leading-relaxed text-muted">{s.body}</p>
            <p className="mono mt-4 truncate border-t border-line pt-3 text-2xs text-subtle group-hover:text-muted">
              {s.code}
            </p>
          </Reveal>
        ))}
      </ol>
    </Section>
  );
}
