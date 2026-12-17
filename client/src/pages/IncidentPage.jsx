import { useState } from 'react';
import { Link, useParams } from 'react-router';
import { fieldErrors } from '../api/client.js';
import { useIncident, useUpdateIncident } from '../api/incidents.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { ActionsPanel } from '../components/ActionsPanel.jsx';
import { SeverityBadge, StatusLabel } from '../components/Badges.jsx';
import { IncidentFields, parseServices } from '../components/IncidentFields.jsx';
import { MutationError } from '../components/MutationError.jsx';
import { Postmortem } from '../components/PostmortemForm.jsx';
import { StatusStrip } from '../components/StatusStrip.jsx';
import { Timeline } from '../components/Timeline.jsx';
import { formatDateTime, formatDuration } from '../lib/format.js';
import { NotFoundPage } from './NotFoundPage.jsx';

export function IncidentPage() {
  const { id } = useParams();
  const { user } = useAuth();
  const { data, error, isPending } = useIncident(id);
  const [editing, setEditing] = useState(false);

  if (isPending) return <p className="text-sm text-muted">Loading incident…</p>;
  if (error?.status === 404) return <NotFoundPage message="This incident does not exist." />;
  if (error) return <p className="text-sm text-sev1">{error.message}</p>;

  const { incident, timeline } = data;
  const canEdit = user.role === 'responder' && incident.status !== 'closed';
  const since = new Date(incident.createdAt).getTime();
  const facts = [
    ['Reported by', incident.reportedBy?.name],
    ['Commander', incident.commander?.name ?? 'Nobody yet'],
    ['Opened', formatDateTime(incident.createdAt)],
    [
      'Time to acknowledge',
      incident.acknowledgedAt && formatDuration(new Date(incident.acknowledgedAt) - since),
    ],
    [
      'Time to resolve',
      incident.resolvedAt && formatDuration(new Date(incident.resolvedAt) - since),
    ],
  ];

  return (
    <div>
      <Link to="/incidents" className="text-sm text-muted hover:text-ink">
        Back to incidents
      </Link>

      <header className="mt-2 mb-5">
        <div className="flex flex-wrap items-center gap-3">
          <SeverityBadge severity={incident.severity} />
          <span className="text-sm text-muted">{incident.key}</span>
          <StatusLabel status={incident.status} />
        </div>
        <h1 className="mt-1.5 text-2xl font-semibold">{incident.title}</h1>
        <p className="mt-1 text-sm text-muted">{incident.services.join(', ')}</p>
        <div className="mt-4">
          <StatusStrip incident={incident} timeline={timeline} />
        </div>
      </header>

      <div className="grid gap-6 lg:grid-cols-[1fr_300px]">
        <div className="min-w-0 space-y-6">
          {editing ? (
            <EditIncident incident={incident} onDone={() => setEditing(false)} />
          ) : (
            incident.description && (
              <p className="max-w-prose text-sm whitespace-pre-wrap">{incident.description}</p>
            )
          )}
          <Postmortem key={incident.status} incident={incident} />
          <Timeline incident={incident} timeline={timeline} />
        </div>

        <aside className="space-y-4 lg:sticky lg:top-6 lg:self-start">
          <div className="panel p-4">
            <ActionsPanel incident={incident} />
            {incident.status === 'closed' && (
              <p className="text-sm text-muted">
                Closed {formatDateTime(incident.closedAt)}. This incident is read-only.
              </p>
            )}
          </div>
          <dl className="panel divide-y divide-line text-sm">
            {facts.map(([label, value]) => (
              <div key={label} className="flex justify-between gap-3 px-4 py-2">
                <dt className="text-muted">{label}</dt>
                <dd className="text-right">{value || '–'}</dd>
              </div>
            ))}
          </dl>
          {canEdit && !editing && (
            <button className="btn-secondary w-full" onClick={() => setEditing(true)}>
              Edit details
            </button>
          )}
        </aside>
      </div>
    </div>
  );
}

function EditIncident({ incident, onDone }) {
  const update = useUpdateIncident(incident.id);
  // Remember the version editing started from (see PostmortemForm for why).
  const [baseVersion] = useState(incident.version);
  const [values, setValues] = useState({
    title: incident.title,
    severity: incident.severity,
    services: incident.services.join(', '),
    description: incident.description,
  });
  const [errors, setErrors] = useState({});

  function submit(e) {
    e.preventDefault();
    const body = {
      title: values.title,
      description: values.description,
      services: parseServices(values.services),
      version: baseVersion,
    };
    if (values.severity !== incident.severity) body.severity = values.severity;
    update.mutate(body, {
      onSuccess: onDone,
      onError: (err) => setErrors(fieldErrors(err.details)),
    });
  }

  return (
    <form onSubmit={submit} className="panel space-y-4 p-4" noValidate>
      <IncidentFields
        values={values}
        onChange={setValues}
        errors={errors}
        severityLocked={incident.status === 'resolved'}
      />
      <MutationError mutation={update} incidentId={incident.id} />
      <div className="flex gap-2">
        <button className="btn-primary" disabled={update.isPending}>
          {update.isPending ? 'Saving…' : 'Save changes'}
        </button>
        <button type="button" className="btn-secondary" onClick={onDone}>
          Cancel
        </button>
      </div>
    </form>
  );
}
