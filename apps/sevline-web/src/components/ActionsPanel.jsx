import { TRANSITIONS, checkTransition } from '@sevline/shared/incident.js';
import { useState } from 'react';
import { useTakeCommand, useTransition } from '../api/incidents.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { Button } from '../ui/Button.jsx';
import { Textarea } from '../ui/Input.jsx';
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
        <Button
          variant={incident.commander ? 'secondary' : 'primary'}
          size="md"
          className="w-full"
          loading={take.isPending}
          onClick={() => take.mutate({ version: incident.version })}
        >
          {incident.commander ? 'Take over command' : 'Take command'}
        </Button>
      )}
      <MutationError mutation={take} incidentId={incident.id} />

      <div>
        <label htmlFor="transition-note" className="mb-1 block text-sm font-medium text-ink">
          Note for the timeline <span className="font-normal text-muted">(optional)</span>
        </label>
        <Textarea
          id="transition-note"
          rows={2}
          maxLength={2000}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Why are you changing the status?"
        />
      </div>

      {forward.map((to) => {
        const check = checkTransition(incident, to);
        return (
          <div key={to}>
            <Button
              variant="primary"
              size="md"
              className="w-full"
              disabled={!check.ok}
              loading={move.isPending}
              onClick={() => go(to)}
            >
              {ACTION_LABEL[to]}
            </Button>
            {!check.ok && <p className="mt-1 text-xs text-muted">{check.message}</p>}
          </div>
        );
      })}
      {back && (
        <Button
          variant="secondary"
          size="md"
          className="w-full"
          loading={move.isPending}
          onClick={() => go('investigating')}
        >
          {backLabel(incident.status)}
        </Button>
      )}
      <MutationError mutation={move} incidentId={incident.id} />
    </div>
  );
}
