export const SEVERITIES = ['SEV1', 'SEV2', 'SEV3', 'SEV4'];

export const SEVERITY_INFO = {
  SEV1: 'Critical: core service down for most users',
  SEV2: 'Major: significant degradation or a key feature unavailable',
  SEV3: 'Minor: limited impact, workaround exists',
  SEV4: 'Low: cosmetic or internal-only',
};

export const STATUSES = ['investigating', 'identified', 'monitoring', 'resolved', 'closed'];

export const OPEN_STATUSES = ['investigating', 'identified', 'monitoring'];

// Allowed moves between statuses. Going backwards is allowed where it happens in
// real incidents (a fix didn't hold, a theory was wrong); skipping ahead is not.
export const TRANSITIONS = {
  investigating: ['identified'],
  identified: ['investigating', 'monitoring'],
  monitoring: ['investigating', 'resolved'],
  resolved: ['investigating', 'closed'],
  closed: [],
};

export const POSTMORTEM_REQUIRED = ['SEV1', 'SEV2'];

// SEVERITIES is ordered worst first, so the lower index is more severe.
export const moreSevere = (a, b) => (SEVERITIES.indexOf(a) <= SEVERITIES.indexOf(b) ? a : b);

// The postmortem obligation follows the worst severity an incident ever had,
// so downgrading a SEV1 to SEV4 before resolving it doesn't skip the postmortem.
export const peakSeverityOf = (incident) => incident.peakSeverity ?? incident.severity;

const filled = (value) => typeof value === 'string' && value.trim() !== '';

export function isPostmortemComplete(postmortem) {
  return filled(postmortem?.summary) && filled(postmortem?.rootCause);
}

/**
 * Decide whether an incident may move to `to`.
 * Returns { ok: true } or { ok: false, code, message } so the server can
 * reject with a precise reason and the client can explain a disabled button.
 */
export function checkTransition(incident, to) {
  const from = incident.status;

  if (!TRANSITIONS[from]?.includes(to)) {
    return {
      ok: false,
      code: 'INVALID_TRANSITION',
      message: `Cannot move from ${from} to ${to}`,
    };
  }
  if (from === 'investigating' && !incident.commander) {
    return {
      ok: false,
      code: 'COMMANDER_REQUIRED',
      message: 'Someone must take command before the incident can progress',
    };
  }
  const peak = peakSeverityOf(incident);
  if (
    to === 'closed' &&
    POSTMORTEM_REQUIRED.includes(peak) &&
    !isPostmortemComplete(incident.postmortem)
  ) {
    return {
      ok: false,
      code: 'POSTMORTEM_REQUIRED',
      message:
        peak === incident.severity
          ? `${peak} incidents need a postmortem (summary and root cause) before closing`
          : `This incident reached ${peak}, so it needs a postmortem (summary and root cause) before closing`,
    };
  }
  return { ok: true };
}
