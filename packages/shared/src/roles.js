// Reporters open incidents and add notes. Responders run them: take command,
// move status, edit details, decide on actions and write postmortems.
// `agent` is a machine role used by Firebreak: it can gather and propose, never decide.
export const ROLES = ['reporter', 'responder', 'agent'];

// Roles a person can hold. Sign-ups are always reporters; `agent` belongs to
// service tokens only, so it must never be settable through the sign-up form.
export const HUMAN_ROLES = ['reporter', 'responder'];

/**
 * Every permission in the system, in one place. Routes name a capability and
 * the table below decides, so "can the agent close an incident?" has exactly
 * one answer and it is readable by both the API and the UI.
 */
export const CAPABILITIES = [
  'incident:create',
  'incident:read',
  'incident:edit',
  'incident:transition',
  'incident:command',
  'note:add',
  'finding:add',
  'action:read',
  'action:create',
  'action:decide',
  'action:result',
  'postmortem:write',
  'postmortem-draft:write',
  'postmortem-draft:accept',
];

const REPORTER = ['incident:create', 'incident:read', 'note:add', 'action:read'];

export const ROLE_CAPABILITIES = {
  reporter: REPORTER,
  responder: [
    ...REPORTER,
    'incident:edit',
    'incident:transition',
    'incident:command',
    'action:decide',
    'postmortem:write',
    'postmortem-draft:accept',
  ],
  // The agent reads, reports and proposes. It is deliberately missing
  // incident:transition, incident:command, action:decide and postmortem:write:
  // humans own the status of an incident, the decision on a fix and the final writeup.
  agent: [
    'incident:create',
    'incident:read',
    'note:add',
    'finding:add',
    'action:read',
    'action:create',
    'action:result',
    'postmortem-draft:write',
  ],
};

export const can = (role, capability) => !!ROLE_CAPABILITIES[role]?.includes(capability);

// Human-readable reason for a 403, so the API message and a disabled button agree.
export const CAPABILITY_DENIED = {
  'incident:transition': 'Only responders can change an incident status',
  'incident:command': 'Only responders can take command',
  'incident:edit': 'Only responders can edit incident details',
  'action:decide': 'Only responders can approve or reject an action',
  'postmortem:write': 'Only responders can write the postmortem',
  'postmortem-draft:write': 'Only Firebreak can write a postmortem draft',
  'postmortem-draft:accept': 'Only responders can accept a postmortem draft',
  'finding:add': 'Only Firebreak can add findings',
  'action:create': 'Only Firebreak can propose an action',
  'action:result': 'Only Firebreak can report an action result',
};

export const deniedMessage = (capability) =>
  CAPABILITY_DENIED[capability] ?? 'You do not have permission to do this';
