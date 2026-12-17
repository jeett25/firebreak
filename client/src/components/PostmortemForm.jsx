import { POSTMORTEM_REQUIRED, peakSeverityOf } from '@sevline/shared';
import { useState } from 'react';
import { useSavePostmortem } from '../api/incidents.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { formatDateTime } from '../lib/format.js';
import { MutationError } from './MutationError.jsx';

const EMPTY = { summary: '', rootCause: '', impact: '', actionItems: [] };

const toForm = (pm) => ({
  summary: pm?.summary ?? '',
  rootCause: pm?.rootCause ?? '',
  impact: pm?.impact ?? '',
  actionItems: (pm?.actionItems ?? []).map(({ title, owner, done }) => ({ title, owner, done })),
});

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
        <PostmortemView pm={incident.postmortem} />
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

function PostmortemForm({ incident }) {
  const save = useSavePostmortem(incident.id);
  const [form, setForm] = useState(() => toForm(incident.postmortem ?? EMPTY));
  // The version the user started editing from. Background refetches must not
  // move it forward, or a concurrent change would be silently overwritten.
  const [baseVersion, setBaseVersion] = useState(incident.version);
  const [saved, setSaved] = useState(false);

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
        },
      },
    );
  }

  return (
    <form onSubmit={submit} className="space-y-3">
      {[
        ['summary', 'Summary', 'What happened, in two or three sentences'],
        ['rootCause', 'Root cause', 'Why it happened, not just what broke'],
        ['impact', 'Impact', 'Who was affected and for how long'],
      ].map(([key, label, placeholder]) => (
        <div key={key}>
          <label htmlFor={`pm-${key}`} className="label">
            {label}
          </label>
          <textarea
            id={`pm-${key}`}
            rows={3}
            maxLength={4000}
            className="field"
            placeholder={placeholder}
            value={form[key]}
            onChange={set(key)}
          />
        </div>
      ))}

      <fieldset>
        <legend className="label">Action items</legend>
        <ul className="space-y-2">
          {form.actionItems.map((item, i) => (
            <li key={i} className="flex items-center gap-2">
              <input
                type="checkbox"
                aria-label="Done"
                checked={item.done}
                onChange={(e) => setItem(i, { done: e.target.checked })}
              />
              <input
                className="field"
                aria-label="Action item"
                placeholder="What needs to change"
                value={item.title}
                maxLength={200}
                onChange={(e) => setItem(i, { title: e.target.value })}
              />
              <input
                className="field w-40"
                aria-label="Owner"
                placeholder="Owner"
                value={item.owner}
                maxLength={60}
                onChange={(e) => setItem(i, { owner: e.target.value })}
              />
              <button
                type="button"
                className="text-sm text-muted hover:text-sev1"
                onClick={() =>
                  setForm({ ...form, actionItems: form.actionItems.filter((_, j) => j !== i) })
                }
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
        <button
          type="button"
          className="mt-2 text-sm font-medium underline-offset-2 hover:underline"
          onClick={() =>
            setForm({
              ...form,
              actionItems: [...form.actionItems, { title: '', owner: '', done: false }],
            })
          }
        >
          Add action item
        </button>
      </fieldset>

      <MutationError mutation={save} incidentId={incident.id} />
      <div className="flex items-center gap-3">
        <button className="btn-primary" disabled={save.isPending}>
          {save.isPending ? 'Saving…' : 'Save postmortem'}
        </button>
        {saved && <span className="text-sm text-st-resolved">Postmortem saved</span>}
      </div>
    </form>
  );
}
