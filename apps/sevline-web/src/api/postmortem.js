import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from './client.js';

/**
 * Copy Firebreak's draft into the editable postmortem. The server writes the draft into
 * `postmortem` but nothing is final: the responder still has to save, and until they do
 * the SEV1/SEV2 close rule is not satisfied by the draft alone.
 */
export function useAcceptPostmortemDraft(incidentId) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body) =>
      api(`/incidents/${incidentId}/postmortem-draft/accept`, { method: 'POST', body }),
    onSettled: (_data, error) => {
      if (error?.code === 'VERSION_CONFLICT') return;
      qc.invalidateQueries({ queryKey: ['incident', incidentId] });
      qc.invalidateQueries({ queryKey: ['incidents'] });
      qc.invalidateQueries({ queryKey: ['stats'] });
    },
  });
}
