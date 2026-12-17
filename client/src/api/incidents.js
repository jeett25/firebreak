import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './client.js';

export function useIncidents(params) {
  const search = new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== undefined && v !== ''),
  );
  return useQuery({
    queryKey: ['incidents', params],
    queryFn: () => api(`/incidents?${search}`),
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
  });
}

export function useIncident(id) {
  return useQuery({
    queryKey: ['incident', id],
    queryFn: () => api(`/incidents/${id}`),
    refetchInterval: 15_000,
  });
}

export function useStats() {
  return useQuery({ queryKey: ['stats'], queryFn: () => api('/stats'), refetchInterval: 30_000 });
}

export function useCreateIncident() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body) => api('/incidents', { method: 'POST', body }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['incidents'] });
      qc.invalidateQueries({ queryKey: ['stats'] });
    },
  });
}

// All writes on one incident share this: after success (or a version conflict)
// refetch the incident, its timeline, the list and the stats.
function useIncidentMutation(id, request) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body) => api(`/incidents/${id}${request.path}`, { method: request.method, body }),
    onSettled: (_data, error) => {
      if (error && error.code === 'VERSION_CONFLICT') return;
      qc.invalidateQueries({ queryKey: ['incident', id] });
      qc.invalidateQueries({ queryKey: ['incidents'] });
      qc.invalidateQueries({ queryKey: ['stats'] });
    },
  });
}

export const useUpdateIncident = (id) => useIncidentMutation(id, { path: '', method: 'PATCH' });
export const useTakeCommand = (id) =>
  useIncidentMutation(id, { path: '/commander', method: 'POST' });
export const useTransition = (id) =>
  useIncidentMutation(id, { path: '/transitions', method: 'POST' });
export const useAddNote = (id) => useIncidentMutation(id, { path: '/notes', method: 'POST' });
export const useSavePostmortem = (id) =>
  useIncidentMutation(id, { path: '/postmortem', method: 'PUT' });
