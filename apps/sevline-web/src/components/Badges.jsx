import { STATUS_LABEL } from '../lib/format.js';

const SEVERITY_STYLE = {
  SEV1: 'bg-sev1 text-white border-sev1',
  SEV2: 'bg-sev2 text-white border-sev2',
  SEV3: 'text-sev3 border-sev3',
  SEV4: 'text-sev4 border-sev4',
};

// Filled for SEV1/2 (page someone now), outlined for SEV3/4.
export function SeverityBadge({ severity }) {
  return (
    <span
      className={`inline-block rounded-sm border px-1.5 py-px text-xs font-semibold ${SEVERITY_STYLE[severity]}`}
    >
      {severity}
    </span>
  );
}

export const STATUS_COLOR = {
  investigating: 'bg-st-investigating',
  identified: 'bg-st-identified',
  monitoring: 'bg-st-monitoring',
  resolved: 'bg-st-resolved',
  closed: 'bg-st-closed',
};

export function StatusLabel({ status }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-sm">
      <span className={`size-2 rounded-full ${STATUS_COLOR[status]}`} aria-hidden />
      {STATUS_LABEL[status]}
    </span>
  );
}
