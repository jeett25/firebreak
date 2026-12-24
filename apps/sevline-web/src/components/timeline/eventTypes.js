/**
 * Which timeline events a machine wrote. Mirrors `AGENT_EVENT_TYPES` in the API's
 * `TimelineEvent` model; it is duplicated here rather than imported because
 * `@sevline/shared` does not carry it and the client must not import from the server.
 * Session 11 should move the list into `@sevline/shared` so the two cannot drift.
 */
export const AGENT_EVENT_TYPES = [
  'agent_finding',
  'action_proposed',
  'action_executed',
  'action_verified',
  'action_failed',
  'action_undone',
  'action_expired',
  'postmortem_drafted',
  'ai_escalated',
];

// Events about an action, whichever side wrote them. They all carry `data.actionId`.
export const ACTION_EVENT_TYPES = [
  'action_proposed',
  'action_approved',
  'action_rejected',
  'action_executed',
  'action_verified',
  'action_failed',
  'action_undone',
  'action_expired',
];
