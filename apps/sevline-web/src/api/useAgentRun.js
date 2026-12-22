import { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { AGENT_RUN, AGENT_RUN_COST, RUN_ID } from '../fixtures/agentRun.js';

/**
 * The AI investigation panel's data source.
 *
 * Firebreak's real stream (`GET /agent/incidents/{id}/stream`) arrives in Session 6. Until
 * then this replays a recorded run from a fixture with its original timing, which is what
 * lets the panel be built and judged — a panel designed against a static array gets the
 * streaming behaviour wrong, and streaming behaviour is most of what this panel is.
 *
 * The reducer below is the part that survives the swap: the real EventSource will dispatch
 * exactly these event objects, so only `useAgentRun` itself changes.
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
  cost: {
    tokensIn: 0,
    tokensOut: 0,
    usd: 0,
    toolCalls: 0,
    wallMs: 0,
    capUsd: AGENT_RUN_COST.capUsd,
  },
};

export function runReducer(state, event) {
  switch (event.type) {
    case 'reset':
      return EMPTY;
    case 'run':
      return { ...state, runId: event.data.runId, status: event.data.status };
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
        cost: { ...state.cost, toolCalls: state.cost.toolCalls + 1 },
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
    case 'cost':
      return { ...state, cost: { ...state.cost, ...event.data } };
    default:
      return state;
  }
}

// Replay faster than real time by default: 10 seconds of agent work is a long time to
// watch while building a panel, and the owner can slow it down from the panel.
const DEFAULT_SPEED = 2;

export function useAgentRun(incidentId, { enabled = true, speed = DEFAULT_SPEED } = {}) {
  const [state, dispatch] = useReducer(runReducer, EMPTY);
  const [finished, setFinished] = useState(false);
  const timers = useRef([]);

  const clear = useCallback(() => {
    for (const timer of timers.current) clearTimeout(timer);
    timers.current = [];
  }, []);

  /**
   * Schedules the whole run as timers. Nothing is dispatched synchronously, including the
   * reset: the effect below may only subscribe to and drive an outside source, never set
   * state in its own body, and a replay is the same work started from a click.
   */
  const schedule = useCallback(() => {
    clear();
    timers.current.push(
      setTimeout(() => {
        dispatch({ type: 'reset' });
        setFinished(false);
      }, 0),
    );
    for (const event of AGENT_RUN) {
      timers.current.push(
        setTimeout(() => {
          dispatch(event);
          // The cost meter climbs with the run instead of appearing at the end, which is
          // the only honest way to show a budget that can stop a run mid-flight.
          const fraction = event.at / AGENT_RUN_COST.wallMs;
          dispatch({
            type: 'cost',
            data: {
              tokensIn: Math.round(AGENT_RUN_COST.tokensIn * fraction),
              tokensOut: Math.round(AGENT_RUN_COST.tokensOut * fraction),
              usd: Number((AGENT_RUN_COST.usd * fraction).toFixed(3)),
              wallMs: event.at,
            },
          });
        }, event.at / speed),
      );
    }
    timers.current.push(setTimeout(() => setFinished(true), AGENT_RUN.at(-1).at / speed + 50));
  }, [clear, speed]);

  useEffect(() => {
    if (!enabled || !incidentId) return;
    schedule();
    return clear;
  }, [enabled, incidentId, schedule, clear]);

  return {
    ...state,
    finished,
    replay: schedule,
    // True while the fixture is standing in for the real stream, so the panel can say so
    // rather than implying an agent is running.
    isMock: true,
    mockRunId: RUN_ID,
  };
}
