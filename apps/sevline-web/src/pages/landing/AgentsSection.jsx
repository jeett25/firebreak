import { Section, Token } from './primitives.jsx';
import { motion, useReducedMotion } from 'motion/react';

/* PROJECT.md §8.4, one card per agent. The tools are the real MCP tool names, because the
   point of the section is that each agent has a small, inspectable surface — not that it is
   "powered by AI". */
const AGENTS = [
  {
    name: 'Incident Commander',
    role: 'Supervisor. Holds no tools of its own; it plans, dispatches, reads the findings back and decides when the evidence is enough.',
    tools: ['service catalog', 'findings', 'dispatch'],
    returns: 'plan, ranked hypotheses, one chosen action, or an escalation',
    accent: true,
  },
  {
    name: 'Metrics',
    role: 'PromQL over Prometheus. Establishes which service the error or latency actually belongs to, and when the curve changed.',
    tools: ['mcp-prometheus: query', 'query_range', 'list_metrics', 'alerts'],
    returns: 'findings with the exact queries used and the key numbers',
  },
  {
    name: 'TraceLog',
    role: 'Jaeger and OpenSearch together: where the failing span path begins, and what the logs on that path say.',
    tools: [
      'mcp-jaeger: search_traces',
      'get_trace',
      'service_dependencies',
      'mcp-opensearch: search_logs',
    ],
    returns: 'failing span paths, error messages, log excerpts',
  },
  {
    name: 'Change',
    role: 'The question a human asks first: what changed just before this started? Deploys and feature flags, with timestamps.',
    tools: ['mcp-changes: recent_changes', 'flag_state', 'flag_history'],
    returns: 'changes near the incident start, each with a timestamp',
  },
  {
    name: 'Knowledge',
    role: 'Hybrid retrieval over runbooks and accepted postmortems: full-text and pgvector fused with RRF, reranked, expanded one hop along the service dependency graph.',
    tools: ['rag: retrieve'],
    returns: 'runbook steps and similar past incidents, with citations',
  },
  {
    name: 'Postmortem',
    role: 'Reads the finished run and the Sevline timeline and drafts the write-up. It cannot accept its own draft.',
    tools: ['run state', 'sevline timeline'],
    returns: 'a PostmortemDraft for a human to edit',
  },
];

export function AgentsSection() {
  const reduce = useReducedMotion();

  return (
    <Section
      id="agents"
      eyebrow="The agents"
      title="Six narrow agents beat one agent with sixteen tools."
      lede="Each specialist has its own prompt, its own small tool surface and its own output contract. They run in parallel and report back to a supervisor that never touches a tool itself — and the single-agent version is kept around as a baseline, so the split has to earn its place in the evals."
    >
      <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {AGENTS.map((a, i) => (
          <motion.li
            key={a.name}
            tabIndex={0}
            className={[
              'group relative overflow-hidden rounded-[var(--radius-feature)] border bg-surface p-5',
              'transition-[border-color,transform,background-color] duration-(--duration-base) ease-(--ease-out)',
              'hover:-translate-y-0.5 hover:border-accent/45 focus-visible:-translate-y-0.5',
              a.accent ? 'border-accent/35' : 'border-line',
            ].join(' ')}
            initial={reduce ? false : { opacity: 0, y: 16 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, margin: '-10%' }}
            transition={{ duration: 0.5, delay: (i % 3) * 0.07, ease: [0.16, 1, 0.3, 1] }}
          >
            {/* Grows from zero on hover and on keyboard focus, so the card reacts the same
                way whichever way you reached it. */}
            <span
              aria-hidden
              className="absolute top-0 bottom-0 left-0 w-[2px] origin-top scale-y-0 bg-accent transition-transform duration-(--duration-base) ease-(--ease-out) group-hover:scale-y-100 group-focus-visible:scale-y-100"
            />
            <h3 className="text-md font-medium text-ink">{a.name}</h3>
            <p className="mt-2 text-sm leading-relaxed text-muted">{a.role}</p>
            <ul className="mt-4 flex flex-wrap gap-1.5">
              {a.tools.map((t) => (
                <li key={t}>
                  <Token tone={a.accent ? 'accent' : 'default'}>{t}</Token>
                </li>
              ))}
            </ul>
            <p className="mt-4 border-t border-line pt-3 text-xs text-subtle">
              <span className="meta mr-2">Returns</span>
              {a.returns}
            </p>
          </motion.li>
        ))}
      </ul>
    </Section>
  );
}
