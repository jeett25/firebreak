import { useQuery } from '@tanstack/react-query';

/**
 * The replay catalogue and one recording, from Firebreak rather than from Sevline.
 *
 * These are `/agent/*` routes, so they go through Caddy's `forward_auth` and the session
 * cookie is the credential — the same arrangement the live agent stream uses, and the reason
 * there is no token here. They are not under `/api`, which is why this file does not use the
 * `api()` wrapper: that wrapper exists to turn Sevline's error envelope into an `ApiError`,
 * and Firebreak answers with FastAPI's `{detail}` instead.
 */
async function agent(path) {
  let response;
  try {
    response = await fetch(`/agent${path}`, { headers: { accept: 'application/json' } });
  } catch {
    throw new Error('unreachable');
  }
  if (response.status === 404) throw new Error('missing');
  if (!response.ok) throw new Error(`failed: ${response.status}`);
  return response.json();
}

export function useReplays() {
  return useQuery({
    queryKey: ['replays'],
    queryFn: () => agent('/replays'),
    // A recording changes only when somebody records one, so there is nothing to poll for.
    staleTime: 60_000,
    retry: false,
  });
}

export function useReplay(id) {
  return useQuery({
    queryKey: ['replay', id],
    queryFn: () => agent(`/replays/${id}`),
    enabled: Boolean(id),
    // Frozen by definition: a bundle is written once and never changes.
    staleTime: Infinity,
    retry: false,
  });
}

/**
 * The newest eval report. Lives here rather than in its own file because it reaches Firebreak
 * through the same unauthenticated-by-Caddy `/agent` path and the same error convention.
 *
 * A deployment that has never run the suite answers `{report: null}` with a note, which is a
 * result rather than an error: the page says so instead of showing a failure.
 */
export function useLatestEval() {
  return useQuery({
    queryKey: ['evals', 'latest'],
    queryFn: () => agent('/evals/latest'),
    // A report is written by a person running the suite, so there is nothing to poll for.
    staleTime: 60_000,
    retry: false,
  });
}
