import { useCallback, useEffect, useReducer, useRef, useState } from 'react';

/**
 * The AI investigation panel's data source: Firebreak's real agent stream.
 *
 * Two requests, in this order, which is the same catch-up contract `useIncidentStream`
 * uses for the timeline:
 *
 *  1. `GET /agent/incidents/:id/run` — the whole run as it stands. A page opened an hour
 *     after a run finished shows the complete investigation without replaying hundreds of
 *     events, and a page opened mid-run starts from the current state rather than from
 *     nothing.
 *  2. `GET /agent/incidents/:id/stream` — server-sent events from that point on, opened
 *     with `lastEventId` so nothing between the snapshot and the subscription is lost.
 *
 * Both are behind Caddy's `forward_auth`, so the session cookie is the credential and
 * there is no token here.
 *
 * `runReducer` below is unchanged from the fixture-replay version this replaced: the
 * recorded run was built on exactly these event shapes so that the swap would be confined
 * to this file. The panel, the reducer and the six result shapes were never touched.
 */

const EMPTY = {
  runId: null,
  status: 'idle',
  plan: null,
  steps: [],
  toolCalls: {},
  findings: [],
  hypotheses: [],
  proposal: null,
  escalation: null,
  // The approval tail. `decision`, `execution` and `verification` are what the verdict card
  // reads to say where the action actually got to, rather than only that one was proposed.
  actionRequestId: null,
  decision: null,
  execution: null,
  verification: null,
  cost: {
    tokensIn: 0,
    tokensOut: 0,
    usd: 0,
    toolCalls: 0,
    llmCalls: 0,
    wallMs: 0,
    capUsd: null,
  },
};

// What an `action` event's status looks like once somebody (or the sweeper) has answered.
const DECISIONS = new Set(['approve', 'reject', 'expired']);

export function runReducer(state, event) {
  switch (event.type) {
    case 'reset':
      return EMPTY;
    // The snapshot from `/run`, applied in one go before the stream opens.
    case 'snapshot':
      return { ...EMPTY, ...event.data };
    case 'run':
      return {
        ...state,
        runId: event.data.runId ?? state.runId,
        status: event.data.status ?? state.status,
      };
    case 'plan':
      return { ...state, plan: event.data };
    case 'step': {
      // A step arrives twice: once running, once done. Merging rather than appending is
      // what keeps the trace from growing a duplicate row for every completion.
      const existing = state.steps.findIndex((s) => s.id === event.data.id);
      if (existing === -1) return { ...state, steps: [...state.steps, event.data] };
      const steps = [...state.steps];
      steps[existing] = { ...steps[existing], ...event.data };
      return { ...state, steps };
    }
    case 'tool_call':
      return {
        ...state,
        toolCalls: { ...state.toolCalls, [event.data.id]: event.data },
        cost: { ...state.cost, toolCalls: Object.keys(state.toolCalls).length + 1 },
      };
    case 'finding':
      if (state.findings.some((f) => f.id === event.data.id)) return state;
      return { ...state, findings: [...state.findings, event.data] };
    case 'hypotheses':
      // Ranked by the Commander, but sorted here too: the panel must not depend on the
      // producer's ordering to show the most likely cause first.
      return { ...state, hypotheses: [...event.data].sort((a, b) => b.confidence - a.confidence) };
    case 'proposal':
      return { ...state, proposal: event.data };
    case 'escalation':
      return { ...state, escalation: event.data };
    // One `action` event is published when the ActionRequest is created, and another when a
    // human answers it. They carry different fields, so the verdict is read from `status`
    // rather than assumed: 'proposed' means the card is waiting, the three decisions mean it
    // has been answered.
    case 'action': {
      const next = {
        ...state,
        actionRequestId: event.data.actionId ?? state.actionRequestId,
      };
      if (DECISIONS.has(event.data.status)) {
        next.decision = {
          decision: event.data.status,
          reason: event.data.reason ?? '',
          by: event.data.by ?? '',
        };
      }
      return next;
    }
    case 'execution':
      return { ...state, execution: event.data };
    case 'verification':
      return { ...state, verification: event.data };
    case 'cost':
      return { ...state, cost: { ...state.cost, ...event.data } };
    default:
      return state;
  }
}

/** The snapshot, mapped onto the reducer's shape. */
function fromSnapshot(run) {
  return {
    runId: run.runId,
    status: run.status,
    plan: run.plan,
    steps: run.steps ?? [],
    toolCalls: run.toolCalls ?? {},
    findings: run.findings ?? [],
    hypotheses: [...(run.hypotheses ?? [])].sort((a, b) => b.confidence - a.confidence),
    proposal: run.proposal,
    escalation: run.escalation,
    actionRequestId: run.actionRequestId ?? null,
    decision: run.decision ?? null,
    execution: run.execution ?? null,
    verification: run.verification ?? null,
    cost: { ...EMPTY.cost, ...(run.cost ?? {}) },
  };
}

// Statuses in which more events are still expected. Anything else is a finished run, so
// the stream is left closed after the snapshot rather than held open for nothing.
const LIVE_STATUSES = new Set([
  'intake',
  'investigating',
  // A run paused on an approval is very much still live: the next event arrives the moment
  // somebody clicks Approve, and closing the stream here would leave the page showing
  // "waiting" until it was reloaded by hand.
  'awaiting_approval',
  'executing',
  'verifying',
]);

export function useAgentRun(incidentId, { enabled = true } = {}) {
  const [state, dispatch] = useReducer(runReducer, EMPTY);
  // 'connecting' | 'live' | 'finished' | 'none' | 'offline'. The panel reads `finished`
  // and `none` to tell "the run is over" from "Firebreak never looked at this".
  const [connection, setConnection] = useState('connecting');
  const [reloads, setReloads] = useState(0);
  const sourceRef = useRef(null);

  const reload = useCallback(() => setReloads((n) => n + 1), []);

  useEffect(() => {
    if (!enabled || !incidentId) return;
    let cancelled = false;
    let source = null;

    const open = async () => {
      dispatch({ type: 'reset' });
      setConnection('connecting');

      let run;
      try {
        const response = await fetch(`/agent/incidents/${incidentId}/run`, {
          headers: { accept: 'application/json' },
        });
        if (response.status === 404) {
          // Firebreak is up and has no run for this incident. A real answer, not an error.
          if (!cancelled) setConnection('none');
          return;
        }
        if (!response.ok) throw new Error(`run request failed: ${response.status}`);
        run = await response.json();
      } catch {
        // Firebreak itself is unreachable. Sevline keeps working; the panel says so.
        if (!cancelled) setConnection('offline');
        return;
      }
      if (cancelled) return;

      dispatch({ type: 'snapshot', data: fromSnapshot(run) });

      if (!LIVE_STATUSES.has(run.status)) {
        setConnection('finished');
        return;
      }

      // `Last-Event-ID` cannot be set on an EventSource, so the resume point goes in the
      // query string and the server reads either.
      source = new EventSource(
        `/agent/incidents/${incidentId}/stream?after=${run.lastEventId ?? 0}`,
      );
      sourceRef.current = source;

      const apply = (type) => (message) => {
        try {
          dispatch({ type, data: JSON.parse(message.data) });
        } catch {
          // A malformed frame is dropped rather than breaking the panel.
        }
      };
      for (const type of [
        'run',
        'plan',
        'step',
        'tool_call',
        'finding',
        'hypotheses',
        'proposal',
        'escalation',
        'cost',
        'action',
        'execution',
        'verification',
      ]) {
        source.addEventListener(type, apply(type));
      }

      source.onopen = () => !cancelled && setConnection('live');
      // EventSource reconnects by itself, resending the last id it saw, so an error is a
      // status change rather than something to handle.
      source.onerror = () => !cancelled && setConnection('connecting');
    };

    open();
    return () => {
      cancelled = true;
      source?.close();
      sourceRef.current = null;
    };
  }, [enabled, incidentId, reloads]);

  return {
    ...state,
    connection,
    reload,
    // True once the run has stopped producing events, which is what the panel uses to
    // decide whether to keep saying "investigating".
    finished: connection === 'finished',
  };
}
