import { Reveal, Section } from './primitives.jsx';

const GROUPS = [
  {
    label: 'Agents',
    items: ['Python 3.12', 'FastAPI', 'LangGraph', 'MCP', 'A2A', 'OpenAI Agents SDK'],
  },
  { label: 'State', items: ['Postgres + pgvector', 'Redis Streams', 'MongoDB'] },
  { label: 'Sevline', items: ['Node 22', 'Express 5', 'React 19', 'Tailwind 4'] },
  {
    label: 'Signals',
    items: ['OpenTelemetry', 'Prometheus', 'Jaeger', 'OpenSearch', 'Docker Compose'],
  },
];

export function StackSection() {
  return (
    <Section
      eyebrow="Built on"
      title="Boring infrastructure, under the interesting part."
      lede="Two agent frameworks on purpose — LangGraph for the investigation graph, the OpenAI Agents SDK behind A2A for execution — so the two halves can only talk through a contract."
    >
      <dl className="grid gap-px overflow-hidden rounded-[var(--radius-feature)] border border-line bg-line sm:grid-cols-2 lg:grid-cols-4">
        {GROUPS.map((g, i) => (
          <Reveal key={g.label} delay={i * 0.05} y={10} className="bg-surface p-5">
            <dt className="meta">{g.label}</dt>
            <dd className="mt-3">
              <ul className="space-y-1.5">
                {g.items.map((item) => (
                  <li key={item} className="mono text-xs text-muted">
                    {item}
                  </li>
                ))}
              </ul>
            </dd>
          </Reveal>
        ))}
      </dl>
    </Section>
  );
}
