import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './client.js';

export const actionKeys = {
  one: (id) => ['action', id],
  forIncident: (incidentId) => ['incident', incidentId, 'actions'],
};

export function useAction(id, { enabled = true } = {}) {
  return useQuery({
    queryKey: actionKeys.one(id),
    queryFn: async () => (await api(`/actions/${id}`)).action,
    enabled: enabled && Boolean(id),
  });
}

export function useIncidentActions(incidentId) {
  return useQuery({
    queryKey: actionKeys.forIncident(incidentId),
    queryFn: async () => (await api(`/incidents/${incidentId}/actions`)).items,
    enabled: Boolean(incidentId),
    // Decided actions stay on the page as a record, so only the pending ones are
    // worth polling for; 20s is below the time it takes to read one card.
    refetchInterval: 20_000,
  });
}

/**
 * Approve or reject. The body carries the version the responder was looking at, which
 * the server compare-and-sets: a second decision on the same action gets 409 rather
 * than overwriting the first. Nothing here is optimistic (DESIGN.md §5) — the cache is
 * only touched once the server has answered.
 *
 * A VERSION_CONFLICT deliberately does not invalidate: the card shows the server's
 * message with its own reload control, and a silent refetch would wipe the reason the
 * responder had just typed.
 */
export function useDecideAction(actionId, incidentId) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body) => api(`/actions/${actionId}/decision`, { method: 'POST', body }),
    onSuccess: ({ action }) => {
      qc.setQueryData(actionKeys.one(actionId), action);
      qc.invalidateQueries({ queryKey: actionKeys.forIncident(incidentId) });
      // Deciding a tier 2 action moves the incident's aiStatus off awaiting_approval.
      qc.invalidateQueries({ queryKey: ['incident', incidentId] });
      qc.invalidateQueries({ queryKey: ['incidents'] });
    },
  });
}

// What the 409 reload button calls: drop every copy of this action the page is holding,
// whoever fetched it (the card's own query, the incident's action list, the incident).
export function useReloadAction(actionId, incidentId) {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: actionKeys.one(actionId) });
    qc.invalidateQueries({ queryKey: actionKeys.forIncident(incidentId) });
    qc.invalidateQueries({ queryKey: ['incident', incidentId] });
  };
}
