import cn from 'clsx';

/* The right-hand stage of the walkthrough console: one small, hand-drawn artifact per
   step — the thing that step actually produces. Everything here is inline SVG, CSS and
   styled divs; no images and no chart library, so the route pays nothing for it.

   The whole stage is decorative. The rail next to it carries every fact in text, and the
   stage is rendered inside an `aria-hidden` wrapper, so nothing is only shown here.

   Animation convention: the *static* CSS of an element is its FINAL frame, and the
   keyframes only declare `from`. Under `prefers-reduced-motion` index.css collapses every
   animation to 1ms, which then lands on exactly that static frame. */

/** Keyframes used by the stages. Mounted once by the console. */
export function StageStyles() {
  return (
    <style>{`
@keyframes fb-draw { from { stroke-dashoffset: 1 } }
@keyframes fb-grow { from { transform: scaleX(0) } }
@keyframes fb-rise { from { opacity: 0; transform: translateY(6px) } }
@keyframes fb-knob { from { transform: translateX(-14px) } }
.fb-draw { stroke-dasharray: 1; stroke-dashoffset: 0; animation: fb-draw 1.1s var(--ease-out) both }
.fb-grow { transform-origin: left center; animation: fb-grow 0.7s var(--ease-out) both }
.fb-rise { animation: fb-rise 0.4s var(--ease-out) both }
.fb-knob { animation: fb-knob 0.45s var(--ease-out) both }
`}</style>
  );
}

/**
 * The shared chrome: a panel with a mono caption, so every stage reads as one set.
 *
 * The body holds a floor height and centres its content. Without it the panel resized on
 * every step — a sparse stage left a short box next to a tall rail, which read as
 * unfinished rather than minimal — and the stage jumped as the active step changed.
 */
function Frame({ label, children, className, note }) {
  return (
    <div className="overflow-hidden rounded-[var(--radius-panel)] border border-line bg-surface shadow-[0_18px_40px_-28px_rgba(0,0,0,0.9)]">
      <div className="flex items-center gap-2 border-b border-line bg-raised px-3.5 py-2.5">
        <span className="size-1.5 rounded-full bg-line-strong" aria-hidden />
        <span className="mono text-2xs text-subtle">{label}</span>
      </div>
      <div className={cn('flex min-h-[17rem] flex-col justify-center p-5', className)}>
        {children}
      </div>
      {note && (
        <p className="border-t border-line bg-sunken/60 px-3.5 py-2 text-2xs text-subtle">{note}</p>
      )}
    </div>
  );
}

function Row({ children, className, ...rest }) {
  return (
    <div
      className={cn(
        'flex items-center gap-2 border-b border-line py-1.5 text-xs last:border-0',
        className,
      )}
      {...rest}
    >
      {children}
    </div>
  );
}

/* ---------------------------------------------------------------- 1 · Fault --------- */

/**
 * A metric chart that rises past its threshold, drawn as a polyline in a 240×80 box.
 * `up` swaps in the falling series used by the verify step. Coordinates are written by
 * hand: y=68 is the floor, y=10 the ceiling, and the dashed rule sits at y=34.
 */
function ErrorChart({ up = true }) {
  const rising = '0,68 28,67 56,68 84,65 104,61 124,46 146,29 168,19 200,13 240,11';
  const falling = '0,13 28,14 56,17 84,21 104,31 124,47 146,59 176,65 208,67 240,68';
  return (
    <svg viewBox="0 0 240 80" className="h-auto w-full" preserveAspectRatio="none">
      <line
        x1="0"
        y1="34"
        x2="240"
        y2="34"
        strokeWidth="1"
        strokeDasharray="3 3"
        className="stroke-line-strong"
        vectorEffect="non-scaling-stroke"
      />
      <polyline
        points={up ? rising : falling}
        fill="none"
        strokeWidth="1.75"
        pathLength="1"
        vectorEffect="non-scaling-stroke"
        className={cn('fb-draw', up ? 'stroke-sev1' : 'stroke-st-resolved')}
      />
    </svg>
  );
}

function FaultStage() {
  return (
    <Frame
      label="flagd · feature flag"
      note="One flag flip is the whole fault. Nothing else about the shop changes."
    >
      <div className="flex items-center justify-between gap-3">
        <span className="mono text-xs text-ink">paymentFailure</span>
        <span className="flex items-center gap-2">
          <span className="mono text-2xs text-accent">on</span>
          <span className="flex h-[18px] w-8 items-center justify-end rounded-full border border-accent/50 bg-accent-soft px-0.5">
            <span className="fb-knob size-3 rounded-full bg-accent" />
          </span>
        </span>
      </div>
      <p className="mono mt-4 text-2xs text-subtle">checkout error ratio</p>
      <div className="mt-1.5 h-20">
        <ErrorChart up />
      </div>
      <p className="mono mt-1 text-2xs text-subtle">dashed rule: the alerting threshold</p>
    </Frame>
  );
}

/* ---------------------------------------------------------------- 2 · Alert --------- */

const PAYLOAD = [
  ['"status"', '"firing"'],
  ['"alertname"', '"CheckoutErrorRatioHigh"'],
  ['"service"', '"payment"'],
  ['"severity"', '"sev2"'],
  ['"fingerprint"', '"a3f1c0d9"'],
];

function AlertStage() {
  return (
    <Frame
      label="POST /alerts/alertmanager"
      note="The fingerprint is what makes a repeated alert idempotent."
    >
      <pre className="mono overflow-hidden text-2xs leading-relaxed text-muted">
        <span className="text-subtle">{'{'}</span>
        {PAYLOAD.map(([k, v], i) => (
          <span key={k} className="fb-rise block pl-3" style={{ animationDelay: `${i * 70}ms` }}>
            <span className="text-muted">{k}</span>
            <span className="text-subtle">: </span>
            <span className="text-ink">{v}</span>
            {i < PAYLOAD.length - 1 && <span className="text-subtle">,</span>}
          </span>
        ))}
        <span className="text-subtle">{'}'}</span>
      </pre>
    </Frame>
  );
}

/* --------------------------------------------------------------- 3 · Intake --------- */

function IntakeStage() {
  return (
    <Frame
      label="redis stream · group by fingerprint"
      note="Three deliveries of one alert become one incident."
    >
      <div className="space-y-px">
        {['14:28:04', '14:28:34', '14:29:04'].map((t, i) => (
          <Row key={t} className="fb-rise" style={{ animationDelay: `${i * 90}ms` }}>
            <span className="mono text-2xs text-subtle">{t}</span>
            <span className="mono text-2xs text-muted">a3f1c0d9</span>
            <span className="mono ml-auto text-2xs text-subtle">dup</span>
          </Row>
        ))}
      </div>
      <div className="mt-3 flex items-center gap-2">
        <span className="h-px flex-1 bg-line" />
        <span className="mono text-2xs text-subtle">collapses into</span>
        <span className="h-px flex-1 bg-line" />
      </div>
      <div className="fb-rise mt-3 flex items-center gap-2 rounded-[var(--radius-control)] border border-line-strong bg-sunken px-3 py-2">
        <span className="mono text-xs text-ink">INC-204</span>
        <span className="text-xs text-muted">Checkout failures</span>
        <span className="mono ml-auto text-2xs text-sev2">SEV2</span>
      </div>
    </Frame>
  );
}

/* ----------------------------------------------------------------- 4 · Plan --------- */

const PLAN = [
  'Confirm the error ratio and its blast radius',
  'Find the first failing span path',
  'List changes and flag flips in the last hour',
  'Pull the payment runbook and past postmortems',
];

function PlanStage() {
  return (
    <Frame
      label="LangGraph · plan node"
      note="Written before any tool runs, so the run can be judged against its own plan."
    >
      <ol className="space-y-2.5">
        {PLAN.map((p, i) => (
          <li
            key={p}
            className="fb-rise flex gap-2.5 text-xs leading-relaxed text-muted"
            style={{ animationDelay: `${i * 90}ms` }}
          >
            <span className="mono text-2xs text-accent">{i + 1}</span>
            <span>{p}</span>
          </li>
        ))}
      </ol>
    </Frame>
  );
}

/* ------------------------------------------------------------ 5 · Specialists ------- */

/* Illustrative of one recorded fixture run, not a measured product figure: the point of
   the picture is the overlap, which is what "in parallel" means. */
const LANES = [
  { name: 'metrics', start: 0, width: 46, took: '1.4s' },
  { name: 'tracelog', start: 4, width: 62, took: '2.1s' },
  { name: 'change', start: 2, width: 38, took: '1.1s' },
  { name: 'knowledge', start: 6, width: 54, took: '1.8s' },
];

function LanesStage() {
  return (
    <Frame
      label="specialists · one recorded run"
      note="Four agents inside one wall-clock window, not a queue."
    >
      <div className="space-y-2.5">
        {LANES.map((l, i) => (
          <div key={l.name} className="flex items-center gap-2">
            <span className="mono w-16 shrink-0 text-2xs text-muted">{l.name}</span>
            <span className="relative h-2 flex-1 rounded-full bg-sunken">
              <span
                className="fb-grow absolute inset-y-0 rounded-full bg-live/70"
                style={{
                  left: `${l.start}%`,
                  width: `${l.width}%`,
                  animationDelay: `${i * 80}ms`,
                }}
              />
            </span>
            <span className="mono w-9 shrink-0 text-right text-2xs text-subtle">{l.took}</span>
          </div>
        ))}
      </div>
      <p className="mono mt-4 text-2xs text-subtle">the bars overlap: the lanes run together</p>
    </Frame>
  );
}

/* ----------------------------------------------------------- 6 · Hypotheses --------- */

const HYPOTHESES = [
  { text: 'paymentFailure flag enabled at 14:28', bar: 86, rank: 'leading', refs: 'F-12 F-17' },
  { text: 'payment pod restarted under load', bar: 34, rank: 'weaker', refs: 'F-09' },
  { text: 'upstream retry storm from frontend', bar: 18, rank: 'weakest', refs: 'F-21' },
];

function HypothesesStage() {
  return (
    <Frame
      label="hypotheses[] + evidence_refs[]"
      note="Every hypothesis carries the finding ids behind it."
    >
      <ol className="space-y-3.5">
        {HYPOTHESES.map((hyp, i) => (
          <li key={hyp.text} className="fb-rise" style={{ animationDelay: `${i * 90}ms` }}>
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-xs leading-snug text-ink">{hyp.text}</span>
              <span className="mono shrink-0 text-2xs text-subtle">{hyp.rank}</span>
            </div>
            <div className="mt-1.5 h-1.5 rounded-full bg-sunken">
              <div
                className={cn(
                  'fb-grow h-full rounded-full',
                  i === 0 ? 'bg-live' : 'bg-line-strong',
                )}
                style={{ width: `${hyp.bar}%`, animationDelay: `${i * 90 + 120}ms` }}
              />
            </div>
            <p className="mono mt-1 text-2xs text-subtle">{hyp.refs}</p>
          </li>
        ))}
      </ol>
    </Frame>
  );
}

/* -------------------------------------------------------------- 7 · Propose --------- */

const DRY_RUN = [
  ['preconditions', 'flag is on · owner service payment'],
  ['blast radius', 'one flag, one service'],
  ['undo plan', 'set paymentFailure = on'],
];

function ProposeStage() {
  return (
    <Frame
      label="A2A · dry_run_action"
      note="The dry run is what makes the blast radius and the undo plan real rather than claimed."
    >
      <div className="rounded-[var(--radius-control)] border border-line-strong bg-sunken p-3">
        <p className="mono text-xs text-ink">disable_flag</p>
        <p className="mono mt-1 text-2xs text-muted">{'{ flag: "paymentFailure" }'}</p>
      </div>
      <dl className="mt-3 space-y-px">
        {DRY_RUN.map(([k, v], i) => (
          <div
            key={k}
            className="fb-rise border-b border-line py-1.5 last:border-0"
            style={{ animationDelay: `${i * 90}ms` }}
          >
            <dt className="mono text-2xs text-subtle">{k}</dt>
            <dd className="mono text-2xs text-muted">{v}</dd>
          </div>
        ))}
      </dl>
      <p className="mono mt-3 text-2xs text-tier2">tier 2 → the graph pauses here</p>
    </Frame>
  );
}

/* -------------------------------------------------------------- 8 · Approve --------- */

function ApproveStage() {
  return (
    <Frame
      label="Sevline · approval card"
      note="Tier 2 never runs without this. The graph stays paused until a person decides."
    >
      <div className="flex items-center gap-2">
        <span className="mono rounded-sm border border-tier2/50 px-1.5 py-0.5 text-2xs text-tier2">
          TIER 2
        </span>
        <span className="text-xs font-medium text-ink">Action requested</span>
        <span className="mono ml-auto text-2xs text-subtle">INC-204 · ACT-3</span>
      </div>
      <p className="mono mt-3 text-xs text-ink">disable_flag paymentFailure</p>
      <p className="mt-2 text-xs leading-relaxed text-muted">
        The flag was flipped at 14:28 and the error ratio followed it. Turning it off reverses the
        change.
      </p>
      <div className="mt-4 flex gap-2">
        <span className="fb-rise rounded-[var(--radius-control)] bg-accent px-3 py-1.5 text-xs font-medium text-accent-ink">
          Approve
        </span>
        <span className="rounded-[var(--radius-control)] border border-line-strong px-3 py-1.5 text-xs font-medium text-muted">
          Reject
        </span>
      </div>
    </Frame>
  );
}

/* --------------------------------------------------------------- 9 · Verify --------- */

function VerifyStage() {
  return (
    <Frame
      label="verify window"
      note="If the signal does not recover, the undo step runs and the Commander escalates."
    >
      <p className="mono text-2xs text-subtle">checkout error ratio, after the action</p>
      <div className="mt-1.5 h-20">
        <ErrorChart up={false} />
      </div>
      <div className="mt-3 space-y-px">
        <Row>
          <span className="mono text-2xs text-muted">recovery signal</span>
          <span className="mono ml-auto text-2xs text-st-resolved">back under threshold</span>
        </Row>
        <Row>
          <span className="mono text-2xs text-muted">if it had not</span>
          <span className="mono ml-auto text-2xs text-subtle">undo_action → escalate</span>
        </Row>
      </div>
    </Frame>
  );
}

/* ----------------------------------------------------------- 10 · Postmortem -------- */

const DIFF = [
  { kind: 'keep', text: 'Root cause: the paymentFailure flag was enabled at 14:28.' },
  { kind: 'cut', text: 'The outage lasted roughly ten minutes.' },
  { kind: 'add', text: 'Checkout failed from 14:28 until the flag was disabled at 14:41.' },
  { kind: 'add', text: 'Action item: flag flips on payment require a second approver.' },
];

function PostmortemStage() {
  return (
    <Frame
      label="draft → human edit"
      note="The draft is not the postmortem. Saving it under your name is."
    >
      <ul className="space-y-2.5">
        {DIFF.map((line, i) => (
          <li
            key={line.text}
            className="fb-rise flex gap-2 text-xs leading-relaxed"
            style={{ animationDelay: `${i * 90}ms` }}
          >
            <span
              className={cn(
                'mono text-2xs',
                line.kind === 'add'
                  ? 'text-st-resolved'
                  : line.kind === 'cut'
                    ? 'text-sev1'
                    : 'text-subtle',
              )}
            >
              {line.kind === 'add' ? '+' : line.kind === 'cut' ? '\u2212' : ' '}
            </span>
            <span
              className={cn(
                line.kind === 'add'
                  ? 'text-ink underline decoration-st-resolved/60 underline-offset-4'
                  : line.kind === 'cut'
                    ? 'text-subtle line-through decoration-sev1/70'
                    : 'text-muted',
              )}
            >
              {line.text}
            </span>
          </li>
        ))}
      </ul>
      <p className="mono mt-4 text-2xs text-subtle">
        a person saves it; a draft never closes a SEV2
      </p>
    </Frame>
  );
}

/** Indexed by step, in the order of the walkthrough. */
export const STAGES = [
  FaultStage,
  AlertStage,
  IntakeStage,
  PlanStage,
  LanesStage,
  HypothesesStage,
  ProposeStage,
  ApproveStage,
  VerifyStage,
  PostmortemStage,
];
