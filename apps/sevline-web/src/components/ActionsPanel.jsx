import { TRANSITIONS, checkTransition } from '@sevline/shared';
import { useState } from 'react';
import { useTakeCommand, useTransition } from '../api/incidents.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { MutationError } from './MutationError.jsx';

const ACTION_LABEL = {
  identified: 'Mark cause identified',
  monitoring: 'Fix applied, start monitoring',
  resolved: 'Mark resolved',
  closed: 'Close incident',
};

const backLabel = (from) => (from === 'resolved' ? 'Reopen' : 'Back to investigating');

export function ActionsPanel({ incident }) {
  const { user } = useAuth();
  const take = useTakeCommand(incident.id);
  const move = useTransition(incident.id);
  const [note, setNote] = useState('');

  if (incident.status === 'closed') return null;
  if (user.role !== 'responder') {
    return (
      <p className="text-sm text-muted">
        Responders run the incident. You can add notes to the timeline below.
      </p>
    );
  }

  const isCommander = incident.commander?.id === user.id;
  const next = TRANSITIONS[incident.status];
  const forward = next.filter((s) => s !== 'investigating');
  const back = next.includes('investigating');

  function go(to) {
    move.mutate(
      { to, note: note.trim() || undefined, version: incident.version },
      {
        onSuccess: () => setNote(''),
      },
    );
  }

  return (
    <div className="space-y-3">
      {!isCommander && (
        <button
          className={incident.commander ? 'btn-secondary w-full' : 'btn-primary w-full'}
          disabled={take.isPending}
          onClick={() => take.mutate({ version: incident.version })}
        >
          {incident.commander ? 'Take over command' : 'Take command'}
        </button>
      )}
      <MutationError mutation={take} incidentId={incident.id} />

      <div>
        <label htmlFor="transition-note" className="label">
          Note for the timeline <span className="font-normal text-muted">(optional)</span>
        </label>
        <textarea
          id="transition-note"
          rows={2}
          maxLength={2000}
          className="field"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Why are you changing the status?"
        />
      </div>

      {forward.map((to) => {
        const check = checkTransition(incident, to);
        return (
          <div key={to}>
            <button
              className="btn-primary w-full"
              disabled={!check.ok || move.isPending}
              onClick={() => go(to)}
            >
              {ACTION_LABEL[to]}
            </button>
            {!check.ok && <p className="mt-1 text-xs text-muted">{check.message}</p>}
          </div>
        );
      })}
      {back && (
        <button
          className="btn-secondary w-full"
          disabled={move.isPending}
          onClick={() => go('investigating')}
        >
          {backLabel(incident.status)}
        </button>
      )}
      <MutationError mutation={move} incidentId={incident.id} />
    </div>
  );
}
