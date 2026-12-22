import { POSTMORTEM_REQUIRED, peakSeverityOf } from '@sevline/shared/incident.js';
import { Trash2 } from 'lucide-react';
import { useState } from 'react';
import { useSavePostmortem } from '../api/incidents.js';
import { useAcceptPostmortemDraft } from '../api/postmortem.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { formatDateTime } from '../lib/format.js';
import { Button, Field, IconButton, Input, Textarea } from '../ui/index.js';
import { MutationError } from './MutationError.jsx';
import { DraftDiff } from './postmortem/DraftDiff.jsx';

const EMPTY = { summary: '', rootCause: '', impact: '', actionItems: [] };

const toForm = (pm) => ({
  summary: pm?.summary ?? '',
  rootCause: pm?.rootCause ?? '',
  impact: pm?.impact ?? '',
  actionItems: (pm?.actionItems ?? []).map(({ title, owner, done }) => ({ title, owner, done })),
});

const FIELDS = [
  ['summary', 'Summary', 'What happened, in two or three sentences'],
  ['rootCause', 'Root cause', 'Why it happened, not just what broke'],
  ['impact', 'Impact', 'Who was affected and for how long'],
];

export function Postmortem({ incident }) {
  const { user } = useAuth();
  const editable = user.role === 'responder' && incident.status === 'resolved';
  const peak = peakSeverityOf(incident);
  const required = POSTMORTEM_REQUIRED.includes(peak);

  if (!['resolved', 'closed'].includes(incident.status)) return null;

  return (
    <section aria-labelledby="pm-heading" className="panel p-4">
      <h2 id="pm-heading" className="text-base font-semibold">
        Postmortem
      </h2>
      <p className="mt-0.5 mb-4 text-sm text-muted">
        {required
          ? `Required before closing, because this incident reached ${peak}: at least a summary and a root cause.`
          : 'Optional for this severity, but still worth a few lines.'}
      </p>
      {editable ? (
        <PostmortemForm incident={incident} />
      ) : (
        <div className="grid gap-4">
          <PostmortemView pm={incident.postmortem} />
          <DraftDiff draft={incident.postmortemDraft} postmortem={incident.postmortem} />
        </div>
      )}
    </section>
  );
}

function PostmortemView({ pm }) {
  if (!pm) return <p className="text-sm text-muted">No postmortem was written.</p>;
  const rows = [
    ['Summary', pm.summary],
    ['Root cause', pm.rootCause],
    ['Impact', pm.impact],
  ];
  return (
    <div className="space-y-3 text-sm">
      {rows.map(([label, text]) =>
        text ? (
          <div key={label}>
            <h3 className="font-medium">{label}</h3>
            <p className="max-w-prose whitespace-pre-wrap text-ink/85">{text}</p>
          </div>
        ) : null,
      )}
      {pm.actionItems.length > 0 && (
        <div>
          <h3 className="font-medium">Action items</h3>
          <ul className="mt-1 space-y-1">
            {pm.actionItems.map((item) => (
              <li
                key={item._id ?? item.title}
                className={item.done ? 'text-muted line-through' : ''}
              >
                {item.title}
                {item.owner && <span className="text-muted"> ({item.owner})</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {pm.updatedAt && (
        <p className="text-xs text-muted">Last updated {formatDateTime(pm.updatedAt)}</p>
      )}
    </div>
  );
}

/**
 * A draft is never the postmortem: `postmortemDraft` is a separate field and the
 * SEV1/SEV2 close rule only reads `postmortem`. Accepting records that a responder took
 * the draft on and fills the editor from it, but writes nothing — pressing Save is the
 * act that creates a postmortem, so the close rule can only ever be satisfied by text a
 * person submitted under their own name.
 */
function AcceptDraftPanel({ incident, dirty, accepted, onAccepted }) {
  const draft = incident.postmortemDraft;
  const accept = useAcceptPostmortemDraft(incident.id);
  const [confirming, setConfirming] = useState(false);
  if (!draft) return null;

  function run() {
    setConfirming(false);
    accept.mutate(
      { version: incident.version },
      { onSuccess: ({ incident: updated }) => onAccepted(updated) },
    );
  }

  return (
    <div className="grid gap-2.5 rounded-[var(--radius-panel)] border border-line-strong bg-raised/60 p-3">
      <div>
        <h3 className="text-sm font-semibold text-ink">Firebreak wrote a draft</h3>
        <p className="mt-0.5 max-w-prose text-sm text-muted">
          On its own the draft is not the postmortem and cannot satisfy the close rule.{' '}
          <span className="text-ink">Accepting loads it into the editor below</span> — read it, edit
          it, then press Save postmortem. Nothing is written until you do.
        </p>
        <p className="mt-1 text-xs text-subtle">
          Written by {draft.generatedBy || 'firebreak'}
          {draft.generatedAt && ` · ${formatDateTime(draft.generatedAt)}`}
        </p>
      </div>

      {confirming ? (
        <div className="grid gap-2">
          <p role="alert" className="text-sm text-ink">
            You have unsaved changes in the editor. Accepting the draft replaces them.
          </p>
          <div className="flex items-center gap-2">
            <Button variant="danger" onClick={run}>
              Replace with the draft
            </Button>
            <Button variant="ghost" onClick={() => setConfirming(false)}>
              Keep my version
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-3">
          <Button
            variant="secondary"
            loading={accept.isPending}
            onClick={() => (dirty ? setConfirming(true) : run())}
          >
            Accept draft
          </Button>
          {accepted && (
            <span role="status" className="text-sm text-sev3">
              Loaded into the editor. Not saved yet — press Save postmortem.
            </span>
          )}
          {!accepted && draft.acceptedAt && (
            <span className="text-xs text-subtle">Accepted {formatDateTime(draft.acceptedAt)}</span>
          )}
        </div>
      )}

      <MutationError mutation={accept} incidentId={incident.id} />
    </div>
  );
}

function PostmortemForm({ incident }) {
  const save = useSavePostmortem(incident.id);
  const [form, setForm] = useState(() => toForm(incident.postmortem ?? EMPTY));
  // The version the user started editing from. Background refetches must not
  // move it forward, or a concurrent change would be silently overwritten.
  const [baseVersion, setBaseVersion] = useState(incident.version);
  const [saved, setSaved] = useState(false);
  const [accepted, setAccepted] = useState(false);

  const set = (key) => (e) => {
    setSaved(false);
    setForm({ ...form, [key]: e.target.value });
  };
  const setItem = (i, patch) => {
    setSaved(false);
    setForm({
      ...form,
      actionItems: form.actionItems.map((it, j) => (j === i ? { ...it, ...patch } : it)),
    });
  };

  // Compared against what is actually stored. Accepting a draft counts as dirty, because
  // accepting writes nothing — the content in the editor is unsaved until Save is pressed.
  const dirty = JSON.stringify(form) !== JSON.stringify(toForm(incident.postmortem ?? EMPTY));

  function submit(e) {
    e.preventDefault();
    const actionItems = form.actionItems.filter((it) => it.title.trim());
    save.mutate(
      { ...form, actionItems, version: baseVersion },
      {
        onSuccess: ({ incident: updated }) => {
          setBaseVersion(updated.version);
          setForm(toForm(updated.postmortem));
          setSaved(true);
          setAccepted(false);
        },
      },
    );
  }

  return (
    <div className="grid gap-4">
      <AcceptDraftPanel
        incident={incident}
        dirty={dirty}
        accepted={accepted}
        onAccepted={(updated) => {
          setBaseVersion(updated.version);
          // The server records the acceptance but never writes `postmortem`, so the
          // editor is filled from the draft itself. Saving is what creates a postmortem.
          setForm(toForm(updated.postmortemDraft));
          setAccepted(true);
          setSaved(false);
        }}
      />

      <form onSubmit={submit} className="grid gap-3">
        {FIELDS.map(([key, label, placeholder]) => (
          <Field key={key} label={label}>
            {(props) => (
              <Textarea
                {...props}
                rows={3}
                maxLength={4000}
                placeholder={placeholder}
                value={form[key]}
                onChange={set(key)}
              />
            )}
          </Field>
        ))}

        <fieldset>
          <legend className="mb-1.5 text-sm font-medium text-ink">Action items</legend>
          <ul className="grid gap-2">
            {form.actionItems.map((item, i) => (
              <li key={i} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  aria-label="Done"
                  className="accent-[var(--c-accent)]"
                  checked={item.done}
                  onChange={(e) => setItem(i, { done: e.target.checked })}
                />
                <Input
                  aria-label="Action item"
                  placeholder="What needs to change"
                  value={item.title}
                  maxLength={200}
                  onChange={(e) => setItem(i, { title: e.target.value })}
                />
                <Input
                  className="w-40"
                  aria-label="Owner"
                  placeholder="Owner"
                  value={item.owner}
                  maxLength={60}
                  onChange={(e) => setItem(i, { owner: e.target.value })}
                />
                <IconButton
                  type="button"
                  variant="ghost"
                  label={`Remove action item ${i + 1}`}
                  onClick={() =>
                    setForm({ ...form, actionItems: form.actionItems.filter((_, j) => j !== i) })
                  }
                >
                  <Trash2 className="size-4" strokeWidth={1.5} aria-hidden />
                </IconButton>
              </li>
            ))}
          </ul>
          <Button
            type="button"
            variant="link"
            className="mt-2"
            onClick={() =>
              setForm({
                ...form,
                actionItems: [...form.actionItems, { title: '', owner: '', done: false }],
              })
            }
          >
            Add action item
          </Button>
        </fieldset>

        <MutationError mutation={save} incidentId={incident.id} />
        <div className="flex items-center gap-3">
          <Button type="submit" variant="primary" size="md" loading={save.isPending}>
            Save postmortem
          </Button>
          {saved && (
            <span role="status" className="text-sm text-st-resolved">
              Postmortem saved
            </span>
          )}
        </div>
      </form>

      <DraftDiff draft={incident.postmortemDraft} postmortem={incident.postmortem} />
    </div>
  );
}
