import { Activity, BookOpen, Bot, Compass, GitCommitHorizontal, Waypoints } from 'lucide-react';

/**
 * The agent table from PROJECT.md §8.4. The labels here are the ones the real stream
 * will send as `agent`, so a new specialist shows up as its raw key rather than
 * silently rendering as something else.
 */
export const AGENTS = {
  commander: { label: 'Commander', icon: Compass, role: 'supervisor' },
  metrics: { label: 'Metrics', icon: Activity, role: 'specialist' },
  tracelog: { label: 'TraceLog', icon: Waypoints, role: 'specialist' },
  change: { label: 'Change', icon: GitCommitHorizontal, role: 'specialist' },
  knowledge: { label: 'Knowledge', icon: BookOpen, role: 'specialist' },
  postmortem: { label: 'Postmortem', icon: BookOpen, role: 'specialist' },
  // The single-agent baseline (PROJECT.md §8.4). It is one agent playing every part, so it
  // is labelled as itself rather than borrowing the Commander's name.
  baseline: { label: 'Single agent', icon: Bot, role: 'supervisor' },
};

export const agentMeta = (agent) =>
  AGENTS[agent] ?? { label: agent, icon: Waypoints, role: 'specialist' };

/**
 * `formatDuration` in lib/format.js is built for incident ages and bottoms out at "<1m",
 * which would collapse every step and tool call in a run to the same string. Agent work
 * is measured in hundreds of milliseconds, so it gets its own formatter.
 */
export function formatMs(ms) {
  if (ms == null) return '–';
  if (ms < 1000) return `${Math.round(ms)}ms`;
  if (ms < 10_000) return `${(ms / 1000).toFixed(1)}s`;
  if (ms < 60_000) return `${Math.round(ms / 1000)}s`;
  const m = Math.floor(ms / 60_000);
  const s = Math.round((ms % 60_000) / 1000);
  return s ? `${m}m ${s}s` : `${m}m`;
}

/** How a finding's `kind` is written for a reader. The timeline and the investigation
 *  panel both show it, and they were disagreeing: "Evidence" in one, "evidence" in the
 *  other, on the same finding. */
export const KIND_LABEL = { hypothesis: 'Hypothesis', evidence: 'Evidence', status: 'Status' };

export const kindLabel = (kind) => KIND_LABEL[kind] ?? kind;

export const pct = (confidence) => `${Math.round(confidence * 100)}%`;

/**
 * Confidence is read off the semantic ramp, never off the brand accent: a coral bar at
 * 90% would read as "Firebreak says so" instead of "the evidence is strong".
 */
export function confidenceTone(confidence) {
  if (confidence >= 0.75) return { bar: 'bg-st-resolved', text: 'text-st-resolved', word: 'high' };
  if (confidence >= 0.4)
    return { bar: 'bg-st-monitoring', text: 'text-st-monitoring', word: 'medium' };
  if (confidence >= 0.15)
    return { bar: 'bg-st-identified', text: 'text-st-identified', word: 'low' };
  return { bar: 'bg-st-closed', text: 'text-st-closed', word: 'ruled out' };
}

export const findingDomId = (id) => `fb-finding-${id}`;

/**
 * How the incident's own `aiStatus` should be narrated at the top of the panel. The
 * distinction that matters is live vs. paused vs. given up: a panel that says
 * "investigating" while the run is parked on a human is the lie this map exists to stop.
 */
export const AI_STATUS_NOTE = {
  idle: 'Firebreak has not started a run on this incident.',
  investigating: 'Agents are investigating. Steps appear as they finish.',
  executing: 'An approved action is running and being verified.',
  awaiting_approval: 'The run is paused. It resumes when a responder decides on the action.',
  done: 'The run finished.',
  escalated: 'Firebreak escalated: it could not reach a conclusion it was willing to act on.',
  unavailable: 'Firebreak never looked at this incident.',
};
