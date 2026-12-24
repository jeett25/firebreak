// An ActionRequest is one proposed fix: "disable flag X on service Y". It carries
// everything a responder needs to decide, and its own lifecycle.

export const ACTION_TIERS = [0, 1, 2];

export const TIER_INFO = {
  0: 'Read-only: gathers information, changes nothing',
  1: 'Low risk: reversible and narrow, runs automatically with a notification',
  2: 'Risky: needs a human approval before it runs',
};

export const ACTION_STATUSES = [
  'proposed',
  'auto_approved',
  'approved',
  'rejected',
  'expired',
  'executing',
  'executed',
  'verified',
  'verification_failed',
  'undone',
  'failed',
];

// Statuses that still need something to happen. Used for "awaiting approval" views.
export const PENDING_ACTION_STATUSES = ['proposed'];
export const OPEN_ACTION_STATUSES = [
  'proposed',
  'auto_approved',
  'approved',
  'executing',
  'verification_failed',
];

// The only moves allowed, as a state machine. Anything else is a 422, which means
// a confused or replayed caller can never put an action in an impossible state.
export const ACTION_TRANSITIONS = {
  proposed: ['approved', 'rejected', 'expired'],
  auto_approved: ['executing', 'expired'],
  approved: ['executing', 'expired'],
  rejected: [],
  expired: [],
  executing: ['executed', 'failed'],
  executed: ['verified', 'verification_failed'],
  verified: [],
  verification_failed: ['undone', 'failed'],
  undone: [],
  failed: [],
};

// Statuses an agent may report back through /actions/:id/result.
//
// `expired` is here, alongside the remediation service's five, for a reason worth stating:
// it is not a result, it is the absence of one. Nobody answered. Firebreak is the side that
// knows when it asked, so Firebreak is the side that has to say the question has gone stale --
// the alternative is an approval card that waits for ever and a paused run that looks
// identical to a dead one.
export const RESULT_STATUSES = [
  'expired',
  'executing',
  'executed',
  'verified',
  'verification_failed',
  'undone',
  'failed',
];

export function checkActionTransition(action, to) {
  const from = action.status;
  if (!ACTION_TRANSITIONS[from]?.includes(to)) {
    return {
      ok: false,
      code: 'INVALID_ACTION_TRANSITION',
      message: `An action cannot go from ${from} to ${to}`,
    };
  }
  return { ok: true };
}

// A tier 1 action is approved by policy, not by a person, so it starts further along.
export const initialActionStatus = (tier) => (tier === 2 ? 'proposed' : 'auto_approved');

// Where an incident's AI run is, shown as a badge on the incident page.
export const AI_STATUSES = [
  'idle',
  'investigating',
  'awaiting_approval',
  'executing',
  'done',
  'escalated',
  'unavailable',
];

export const INCIDENT_SOURCES = ['human', 'firebreak'];

export const FINDING_KINDS = ['hypothesis', 'evidence', 'status'];
