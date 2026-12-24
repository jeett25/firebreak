import { RichText } from '../ui/index.js';
import { can } from '@sevline/shared/roles.js';
import { useCallback, useState } from 'react';
import { useParams } from 'react-router';
import { fieldErrors } from '../api/client.js';
import { useIncident, useUpdateIncident } from '../api/incidents.js';
import { useIncidentStream } from '../api/useIncidentStream.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { ActionsPanel } from '../components/ActionsPanel.jsx';
import { IncidentFields, parseServices } from '../components/IncidentFields.jsx';
import { MutationError } from '../components/MutationError.jsx';
import { Postmortem } from '../components/PostmortemForm.jsx';
import { Timeline } from '../components/Timeline.jsx';
import { APPROVALS_DOM_ID, InvestigationPanel } from '../components/agent/InvestigationPanel.jsx';
import { ApprovalList } from '../components/approval/index.js';
import { DetailsRail } from '../components/incident/DetailsRail.jsx';
import { IncidentHeader } from '../components/incident/IncidentHeader.jsx';
import { Button } from '../ui/Button.jsx';
import { Skeleton } from '../ui/Skeleton.jsx';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../ui/Tabs.jsx';
import { NotFoundPage } from './NotFoundPage.jsx';

export function IncidentPage() {
  const { id } = useParams();
  const { user } = useAuth();
  const { data, error, isPending } = useIncident(id);
  // Events are pushed into the same query entry `useIncident` reads from, so the page
  // has one source of truth whether a change arrived by push or by refetch.
  const { status: streamStatus } = useIncidentStream(id, { enabled: !error });
  const [editing, setEditing] = useState(false);

  // An evidence chip anywhere on the page scrolls to the finding in the timeline.
  const scrollToFinding = useCallback((findingId) => {
    const target =
      document.getElementById(`finding-${findingId}`) ??
      document.getElementById(`fb-finding-${findingId}`);
    if (!target) return;
    target.scrollIntoView({ behavior: 'smooth', block: 'center' });
    // A ring rather than a background flash: the row keeps its own colours, and the
    // highlight has to survive being read twice in a row.
    target.animate(
      [{ boxShadow: '0 0 0 2px var(--c-accent)' }, { boxShadow: '0 0 0 2px transparent' }],
      { duration: 1400, easing: 'var(--ease-out)' },
    );
  }, []);

  if (isPending) return <IncidentSkeleton />;
  if (error?.status === 404) return <NotFoundPage message="This incident does not exist." />;
  if (error) return <p className="text-sm text-sev1">{error.message}</p>;

  const { incident, timeline } = data;
  const canEdit = can(user.role, 'incident:edit') && incident.status !== 'closed';

  return (
    <div className="min-w-0">
      <IncidentHeader
        incident={incident}
        timeline={timeline}
        actions={
          canEdit &&
          !editing && (
            <Button variant="secondary" onClick={() => setEditing(true)}>
              Edit details
            </Button>
          )
        }
      />

      {/* The approval card sits at the top of the main column, not inside the
          investigation panel as DESIGN.md §4 sketches it. It is the one thing on this
          page that blocks on a person, and a rail is where things go to be ignored. */}
      {/* The margin lives on the list, not on a wrapper: with no action to show the
          component renders nothing, and a wrapper would leave its gap behind. */}
      <ApprovalList
        incident={incident}
        onEvidenceClick={scrollToFinding}
        className="mb-5"
        id={APPROVALS_DOM_ID}
      />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="grid min-w-0 content-start gap-5">
          {editing ? (
            <EditIncident incident={incident} onDone={() => setEditing(false)} />
          ) : (
            incident.description && (
              // The alert payload Firebreak writes here keeps full ISO instants, which is
              // right for a stored record and unreadable in a sentence. RichText converts
              // each one to the reader's clock and keeps the exact value in the tooltip,
              // so the data stays precise and the page stays legible.
              <p className="max-w-prose text-sm whitespace-pre-wrap text-ink/85">
                <RichText>{incident.description}</RichText>
              </p>
            )
          )}

          {/* Tabs rather than two stacked streams: the timeline is the record and the
              investigation is the working-out, and an incident page is long enough. */}
          <Tabs defaultValue="timeline">
            <TabsList>
              <TabsTrigger value="timeline" count={timeline.length}>
                Timeline
              </TabsTrigger>
              <TabsTrigger value="investigation">Investigation</TabsTrigger>
              {(incident.postmortem ||
                incident.postmortemDraft ||
                incident.status === 'resolved') && (
                <TabsTrigger value="postmortem">Postmortem</TabsTrigger>
              )}
            </TabsList>

            <TabsContent value="timeline" className="pt-4">
              <Timeline
                incident={incident}
                timeline={timeline}
                streamStatus={streamStatus}
                onEvidenceClick={scrollToFinding}
              />
            </TabsContent>
            <TabsContent value="investigation" className="pt-4">
              <InvestigationPanel incidentId={incident.id} aiStatus={incident.aiStatus} />
            </TabsContent>
            <TabsContent value="postmortem" className="pt-4">
              <Postmortem key={incident.status} incident={incident} />
            </TabsContent>
          </Tabs>
        </div>

        <aside className="grid content-start gap-4 xl:sticky xl:top-18 xl:self-start">
          {incident.status !== 'closed' && (
            <div className="panel p-3.5">
              <ActionsPanel incident={incident} />
            </div>
          )}
          <DetailsRail incident={incident} />
        </aside>
      </div>
    </div>
  );
}

function IncidentSkeleton() {
  return (
    <div className="grid gap-5" role="status" aria-label="Loading incident">
      <Skeleton className="h-4 w-24" />
      <div className="grid gap-2">
        <Skeleton className="h-4 w-40" />
        <Skeleton className="h-6 w-2/3" />
        <Skeleton className="h-3 w-48" />
      </div>
      <Skeleton className="h-2.5" />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <Skeleton className="h-80" />
        <Skeleton className="h-56" />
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
    <form onSubmit={submit} className="panel grid gap-4 p-4" noValidate>
      <IncidentFields
        values={values}
        onChange={setValues}
        errors={errors}
        severityLocked={incident.status === 'resolved'}
      />
      <MutationError mutation={update} incidentId={incident.id} />
      <div className="flex gap-2">
        <Button type="submit" variant="primary" size="md" loading={update.isPending}>
          Save changes
        </Button>
        <Button type="button" variant="ghost" size="md" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

export default IncidentPage;
