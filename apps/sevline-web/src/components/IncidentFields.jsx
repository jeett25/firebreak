import { SEVERITIES, SEVERITY_INFO } from '@sevline/shared/incident.js';
import { FieldError } from './FormError.jsx';

// Shared by "Report incident" and "Edit details" so both forms look and
// validate the same way.
export function IncidentFields({ values, onChange, errors, severityLocked }) {
  const set = (key) => (e) => onChange({ ...values, [key]: e.target.value });
  return (
    <>
      <div>
        <label htmlFor="title" className="mb-1 block text-sm font-medium text-ink">
          What is broken?
        </label>
        <input
          id="title"
          className="w-full rounded-[var(--radius-control)] border border-line bg-sunken px-2.5 py-1.5 text-base text-ink placeholder:text-subtle hover:border-line-strong focus:border-accent focus:outline-none aria-invalid:border-sev1"
          maxLength={120}
          value={values.title}
          onChange={set('title')}
          placeholder="Checkout API returning 502s for EU customers"
          aria-invalid={Boolean(errors.title)}
          aria-describedby="title-error"
        />
        <FieldError id="title-error" message={errors.title} />
      </div>

      <fieldset>
        <legend className="mb-1 block text-sm font-medium text-ink">Severity</legend>
        <div className="grid gap-1.5 sm:grid-cols-2">
          {SEVERITIES.map((sev) => (
            <label
              key={sev}
              className={`flex cursor-pointer gap-2 rounded border px-2.5 py-2 text-sm has-checked:border-ink has-checked:bg-canvas ${
                severityLocked ? 'cursor-not-allowed opacity-60' : ''
              } border-line`}
            >
              <input
                type="radio"
                name="severity"
                value={sev}
                checked={values.severity === sev}
                onChange={set('severity')}
                disabled={severityLocked}
                className="mt-0.5"
              />
              <span>
                <span className="font-semibold">{sev}</span>
                <span className="block text-muted">{SEVERITY_INFO[sev]}</span>
              </span>
            </label>
          ))}
        </div>
        {severityLocked && (
          <p className="mt-1 text-xs text-muted">
            Severity is locked once an incident is resolved.
          </p>
        )}
        <FieldError message={errors.severity} />
      </fieldset>

      <div>
        <label htmlFor="services" className="mb-1 block text-sm font-medium text-ink">
          Affected services
        </label>
        <input
          id="services"
          className="w-full rounded-[var(--radius-control)] border border-line bg-sunken px-2.5 py-1.5 text-base text-ink placeholder:text-subtle hover:border-line-strong focus:border-accent focus:outline-none aria-invalid:border-sev1"
          value={values.services}
          onChange={set('services')}
          placeholder="checkout-api, eu-west-lb"
          aria-invalid={Boolean(errors.services)}
          aria-describedby="services-hint"
        />
        <p id="services-hint" className="mt-1 text-xs text-muted">
          Separate with commas.
        </p>
        <FieldError message={errors.services} />
      </div>

      <div>
        <label htmlFor="description" className="mb-1 block text-sm font-medium text-ink">
          Details <span className="font-normal text-muted">(optional)</span>
        </label>
        <textarea
          id="description"
          rows={4}
          maxLength={4000}
          className="w-full rounded-[var(--radius-control)] border border-line bg-sunken px-2.5 py-1.5 text-base text-ink placeholder:text-subtle hover:border-line-strong focus:border-accent focus:outline-none aria-invalid:border-sev1"
          value={values.description}
          onChange={set('description')}
          placeholder="Since when, who is affected, error messages, links to dashboards"
        />
      </div>
    </>
  );
}

export const parseServices = (text) => [
  ...new Set(
    text
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean),
  ),
];
