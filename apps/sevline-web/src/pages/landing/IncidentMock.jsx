import { motion, useReducedMotion } from 'motion/react';
import { LiveDot, SeverityBadge, TierBadge } from '../../ui/index.js';

/* An illustrative render of the Sevline incident page, built from the same primitives the
   real screen uses so the marketing shot can never drift from the product. Every value in
   it is an example, not a recorded run — the caption in the hero says so. */

const FINDINGS = [
  {
    agent: 'Metrics',
    tool: 'mcp-prometheus: query_range',
    body: 'payment error ratio 0.00 → 0.42, step change at 14:31',
    tone: 'text-sev2',
  },
  {
    agent: 'TraceLog',
    tool: 'mcp-jaeger: search_traces',
    body: 'failing spans originate in payment, not in checkout',
    tone: 'text-sev2',
  },
  {
    agent: 'Knowledge',
    tool: 'rag: retrieve',
    body: 'runbook payment / high error rate, §2 "flag rollback"',
    tone: 'text-muted',
  },
];

function Row({ children, className = '' }) {
  return <div className={`border-t border-line px-3 py-2 ${className}`}>{children}</div>;
}

export function IncidentMock() {
  const reduce = useReducedMotion();
  const stagger = reduce
    ? {}
    : {
        initial: 'out',
        animate: 'in',
        variants: { in: { transition: { staggerChildren: 0.18, delayChildren: 0.35 } } },
      };
  const item = reduce
    ? {}
    : {
        variants: {
          out: { opacity: 0, y: 8 },
          in: { opacity: 1, y: 0, transition: { duration: 0.4, ease: [0.16, 1, 0.3, 1] } },
        },
      };

  return (
    <div className="panel overflow-hidden bg-surface text-sm shadow-[var(--shadow-float)]">
      {/* Incident header, as it appears in Sevline */}
      <div className="flex items-center gap-2 bg-raised px-3 py-2">
        <span className="mono text-xs text-muted">INC-204</span>
        <SeverityBadge severity="SEV2" />
        <span className="inline-flex items-center gap-1.5 text-xs text-st-investigating">
          <span className="size-1.5 rounded-full bg-st-investigating" aria-hidden />
          Investigating
        </span>
        <span className="mono ml-auto text-2xs text-subtle">14:33 · 2m</span>
      </div>
      <div className="px-3 pt-2.5 pb-3">
        <p className="font-medium text-ink">Checkout error rate above threshold</p>
        <p className="mono mt-1.5 text-2xs leading-relaxed text-subtle">
          alert: CheckoutErrorRateHigh · service=checkout
          <br />
          {'expr: rate(http_requests_total{status=~"5..",job="checkout"}[5m]) > 0.05'}
        </p>
      </div>

      <Row className="flex items-center gap-2 bg-sunken/60">
        <LiveDot />
        <span className="meta text-live">Firebreak · investigating</span>
        <span className="mono ml-auto text-2xs text-subtle">4 agents · 11 tool calls</span>
      </Row>

      <motion.div {...stagger}>
        {FINDINGS.map((f) => (
          <motion.div key={f.agent} {...item}>
            <Row>
              <div className="flex items-baseline gap-2">
                <span className="text-xs font-medium text-ink">{f.agent}</span>
                <span className="mono truncate text-2xs text-subtle">{f.tool}</span>
              </div>
              <p className={`mt-1 text-xs ${f.tone}`}>{f.body}</p>
            </Row>
          </motion.div>
        ))}

        {/* The one streaming line: the change agent's finding types itself in, which is
            what a live run actually looks like on the timeline. */}
        <motion.div {...item}>
          <Row>
            <div className="flex items-baseline gap-2">
              <span className="text-xs font-medium text-ink">Change</span>
              <span className="mono truncate text-2xs text-subtle">mcp-changes: flag_history</span>
            </div>
            <p className="mt-1 text-xs text-accent">
              <span className="fb-type">flag paymentFailure enabled 14:28, 3m before alert</span>
              <span
                className="fb-caret ml-px inline-block h-3 w-px bg-accent align-middle"
                aria-hidden
              />
            </p>
          </Row>
        </motion.div>

        <motion.div {...item}>
          <Row className="bg-sunken/60">
            <div className="flex items-center justify-between gap-3">
              <span className="meta">Ranked hypothesis</span>
              <span className="mono text-2xs text-muted">confidence 0.86</span>
            </div>
            <p className="mt-1.5 text-xs text-ink">
              Feature flag <span className="mono text-accent">paymentFailure</span> is enabled on{' '}
              <span className="mono">payment</span>
            </p>
            <div className="mt-2 h-1 w-full overflow-hidden rounded-full bg-line">
              <motion.div
                className="h-full rounded-full bg-accent"
                initial={reduce ? false : { width: 0 }}
                animate={{ width: '86%' }}
                transition={{ duration: 0.9, delay: 1.5, ease: [0.16, 1, 0.3, 1] }}
              />
            </div>
            <div className="mt-2 flex flex-wrap gap-1">
              {['F-12 metrics', 'F-14 traces', 'F-17 flag_history'].map((chip) => (
                <span
                  key={chip}
                  className="mono rounded-sm border border-line-strong px-1 py-px text-2xs text-muted"
                >
                  {chip}
                </span>
              ))}
            </div>
          </Row>
        </motion.div>
      </motion.div>
    </div>
  );
}

/** The approval card as it sits in the run, floated in front of the panel in the hero. */
export function ApprovalMiniCard() {
  return (
    <div className="w-[20rem] rounded-[var(--radius-panel)] border border-tier2/50 bg-surface shadow-[var(--shadow-float)]">
      <div className="flex items-center gap-2 border-b border-line px-3 py-2">
        <TierBadge tier={2} />
        <span className="text-xs font-medium text-ink">Awaiting approval</span>
        <span className="mono ml-auto text-2xs text-subtle">run paused</span>
      </div>
      <div className="px-3 py-2.5">
        <p className="mono text-xs text-ink">disable_flag</p>
        <p className="mono mt-1 text-2xs text-muted">{'{ "flag_key": "paymentFailure" }'}</p>
        <p className="mt-2 text-xs leading-relaxed text-muted">
          Blast radius: the payment service only. Undo: restore the previous flag value.
        </p>
      </div>
      <div className="flex gap-2 border-t border-line px-3 py-2">
        <span className="inline-flex h-7 flex-1 items-center justify-center rounded-[var(--radius-control)] bg-accent text-xs font-medium text-accent-ink">
          Approve
        </span>
        <span className="inline-flex h-7 items-center justify-center rounded-[var(--radius-control)] border border-line-strong px-3 text-xs text-muted">
          Reject
        </span>
      </div>
    </div>
  );
}
