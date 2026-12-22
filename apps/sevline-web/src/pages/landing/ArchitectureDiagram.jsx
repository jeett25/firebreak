import { useRef } from 'react';
import { motion, useInView, useReducedMotion } from 'motion/react';

/* The system diagram, drawn by hand in SVG rather than generated, so every box is a real
   service from PROJECT.md §4.1 and the arrows are the real call directions. The numbers in
   the corners are the step numbers in the walkthrough next to it. */

const W = 1000;
const H = 600;

const NODES = [
  {
    id: 'otel',
    x: 24,
    y: 48,
    w: 196,
    step: '1',
    title: 'OTel Demo',
    sub: 'astronomy shop · flagd',
  },
  {
    id: 'prom',
    x: 278,
    y: 48,
    w: 196,
    step: '2',
    title: 'Prometheus + Alertmanager',
    sub: 'rule fires → webhook',
  },
  {
    id: 'intake',
    x: 532,
    y: 48,
    w: 196,
    step: '3',
    title: 'Firebreak intake',
    sub: 'redis stream · fingerprint',
  },
  {
    id: 'cmdr',
    x: 786,
    y: 48,
    w: 190,
    step: '4·6',
    title: 'Incident Commander',
    sub: 'LangGraph supervisor',
    tone: 'accent',
  },
  { id: 'metrics', x: 120, y: 232, w: 194, title: 'Metrics', sub: 'mcp-prometheus' },
  { id: 'tracelog', x: 334, y: 232, w: 194, title: 'TraceLog', sub: 'mcp-jaeger · opensearch' },
  { id: 'change', x: 548, y: 232, w: 194, title: 'Change', sub: 'mcp-changes · flagd' },
  { id: 'knowledge', x: 762, y: 232, w: 194, title: 'Knowledge', sub: 'RAG · pgvector + FTS' },
  {
    id: 'sevline',
    x: 24,
    y: 360,
    w: 470,
    step: '7',
    title: 'Sevline — system of record + human UI',
    sub: 'timeline · agent_finding · ActionRequest · SSE',
  },
  {
    id: 'approval',
    x: 534,
    y: 360,
    w: 200,
    step: '8',
    title: 'Human approval gate',
    sub: 'tier 2 → interrupt()',
    tone: 'tier2',
  },
  {
    id: 'remediation',
    x: 776,
    y: 360,
    w: 200,
    step: '9',
    title: 'remediation (A2A)',
    sub: 'the only writer · policy.yaml',
    tone: 'accent',
  },
  {
    id: 'postmortem',
    x: 24,
    y: 476,
    w: 250,
    step: '10',
    title: 'Postmortem draft',
    sub: 'a human edits and accepts',
  },
  {
    id: 'verify',
    x: 776,
    y: 476,
    w: 200,
    title: 'Verify, or undo',
    sub: 'metric window, then revert',
  },
];

const EDGES = [
  { d: 'M220 80 H270', packet: true },
  { d: 'M474 80 H524', packet: true },
  { d: 'M728 80 H778', packet: true },
  // Commander fans out over the MCP bus, then the bus feeds each specialist.
  { d: 'M881 112 V136 Q881 150 867 150 H134 Q120 150 120 164 V168' },
  { d: 'M217 198 V224' },
  { d: 'M431 198 V224' },
  { d: 'M645 198 V224' },
  { d: 'M859 198 V224' },
  // Findings land on Sevline's timeline.
  { d: 'M217 296 V352' },
  { d: 'M431 296 V330 H300 V352' },
  { d: 'M645 296 V330 H460 V352' },
  { d: 'M859 296 V330 H470 V352' },
  { d: 'M494 392 H526', packet: true },
  { d: 'M734 392 H768', packet: true },
  { d: 'M876 424 V468' },
  { d: 'M149 424 V468' },
  // The approved action is executed against the target system, closing the loop.
  { d: 'M876 540 V574 H14 V80 H20', packet: true, slow: true },
];

/** The step number, hung off a node's top-left corner so it never crowds the label. */
function StepBadge({ x, y, label }) {
  const w = 14 + label.length * 6;
  return (
    <g>
      <rect
        x={x}
        y={y}
        width={w}
        height="18"
        rx="6"
        className="fill-sunken stroke-accent/50"
        strokeWidth="1"
      />
      <text
        x={x + w / 2}
        y={y + 9}
        fontSize="9"
        textAnchor="middle"
        dominantBaseline="central"
        className="mono fill-accent"
      >
        {label}
      </text>
    </g>
  );
}

function Node({ x, y, w, h = 64, step, title, sub, tone }) {
  const box =
    tone === 'accent'
      ? 'fill-raised stroke-accent/45'
      : tone === 'tier2'
        ? 'fill-raised stroke-tier2/50'
        : 'fill-surface stroke-line-strong';
  return (
    <g>
      <rect x={x} y={y} width={w} height={h} rx="8" className={box} strokeWidth="1" />
      <text x={x + 14} y={y + 26} fontSize="12.5" className="fill-ink font-sans font-medium">
        {title}
      </text>
      <text x={x + 14} y={y + 45} fontSize="10.5" className="mono fill-subtle">
        {sub}
      </text>
      {step && <StepBadge x={x - 7} y={y - 9} label={step} />}
    </g>
  );
}

export function ArchitectureDiagram() {
  const reduce = useReducedMotion();
  const ref = useRef(null);
  const inView = useInView(ref, { once: false, margin: '-15% 0px -15% 0px' });

  return (
    <figure ref={ref} className={inView ? 'fb-flow-on' : undefined}>
      <div className="overflow-hidden rounded-[var(--radius-feature)] border border-line bg-sunken p-3 sm:p-5">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="hidden h-auto w-full md:block"
          role="img"
          aria-label="Firebreak architecture: the OTel Demo is watched by Prometheus and Alertmanager, whose webhook reaches Firebreak intake; a LangGraph commander dispatches Metrics, TraceLog, Change and Knowledge agents over read-only MCP; their findings are written to Sevline, where a human approves tier 2 actions; the remediation service is the only component that writes to the target system, and it verifies or undoes the action afterwards."
        >
          <defs>
            <marker
              id="fb-arrow"
              viewBox="0 0 8 8"
              refX="6.5"
              refY="4"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M0 1 L7 4 L0 7 z" className="fill-line-strong" />
            </marker>
          </defs>

          {EDGES.map((e, i) => (
            <g key={e.d}>
              <motion.path
                d={e.d}
                fill="none"
                strokeWidth="1.25"
                className="stroke-line-strong"
                markerEnd="url(#fb-arrow)"
                initial={reduce ? false : { pathLength: 0, opacity: 0 }}
                whileInView={{ pathLength: 1, opacity: 1 }}
                viewport={{ once: true, margin: '-15%' }}
                transition={{ duration: 0.7, delay: 0.1 + i * 0.07, ease: [0.16, 1, 0.3, 1] }}
              />
              {e.packet && (
                <circle
                  r="3"
                  className="fb-packet fill-accent"
                  style={{
                    offsetPath: `path("${e.d}")`,
                    animationDelay: `${i * 0.25}s`,
                    animationDuration: e.slow ? '5s' : '2.8s',
                  }}
                  aria-hidden
                />
              )}
            </g>
          ))}

          {/* The MCP bus: one read-only transport, four specialists. */}
          <rect
            x="120"
            y="168"
            width="836"
            height="30"
            rx="6"
            className="fill-surface stroke-line"
            strokeWidth="1"
          />
          <text x="134" y="187" fontSize="10.5" className="mono fill-muted">
            MCP · streamable HTTP · read-only tools
          </text>
          <StepBadge x={113} y={161} label="5" />

          {NODES.map((n) => (
            <Node key={n.id} {...n} />
          ))}

          <text x="24" y="560" fontSize="10.5" className="mono fill-subtle">
            accepted postmortems are indexed into the knowledge base
          </text>
          <text x="560" y="566" fontSize="10.5" className="mono fill-subtle">
            executed against the target system
          </text>
        </svg>

        <DiagramStack />
      </div>
      <figcaption className="mt-3 text-xs text-subtle">
        Read-only paths are hairlines; the only write path in the system is remediation → the
        target, and it runs after the approval gate.
      </figcaption>
    </figure>
  );
}

/** Phone fallback: the same nodes as a vertical chain, which is readable at 360px. */
function DiagramStack() {
  return (
    <ol className="space-y-px md:hidden">
      {NODES.map((n, i) => (
        <li key={n.id} className="relative pl-5">
          {i < NODES.length - 1 && (
            <span className="absolute top-0 bottom-0 left-[7px] w-px bg-line" aria-hidden />
          )}
          <span
            className="absolute top-3.5 left-1 size-1.5 rounded-full bg-accent/70"
            aria-hidden
          />
          <div className="border-b border-line py-2.5">
            <p className="text-sm font-medium text-ink">
              {n.step && <span className="mono mr-1.5 text-2xs text-accent">{n.step}</span>}
              {n.title}
            </p>
            <p className="mono mt-0.5 text-2xs text-subtle">{n.sub}</p>
          </div>
        </li>
      ))}
    </ol>
  );
}
