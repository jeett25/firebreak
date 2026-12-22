// One label and one tone per action status. The label is always shown, so the colour
// is reinforcement and never the only signal (DESIGN.md §5).
export const ACTION_STATUS = {
  proposed: { label: 'Awaiting approval', tone: 'border-accent/60 text-accent' },
  auto_approved: { label: 'Auto-approved by policy', tone: 'border-tier1/60 text-tier1' },
  approved: { label: 'Approved', tone: 'border-st-resolved/60 text-st-resolved' },
  rejected: { label: 'Rejected', tone: 'border-sev1/60 text-sev1' },
  expired: { label: 'Expired', tone: 'border-line-strong text-subtle' },
  executing: { label: 'Executing', tone: 'border-live/60 text-live' },
  executed: { label: 'Executed', tone: 'border-tier1/60 text-tier1' },
  verified: { label: 'Verified', tone: 'border-st-resolved/60 text-st-resolved' },
  verification_failed: { label: 'Verification failed', tone: 'border-sev2/60 text-sev2' },
  undone: { label: 'Undone', tone: 'border-line-strong text-muted' },
  failed: { label: 'Failed', tone: 'border-sev1/60 text-sev1' },
};

export const actionStatusLabel = (status) => ACTION_STATUS[status]?.label ?? status;

// A decision was taken by a person, whatever happened to the action afterwards.
export const isDecided = (action) => Boolean(action.decidedAt);
