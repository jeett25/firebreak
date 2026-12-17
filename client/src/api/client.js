// Thin fetch wrapper. Every failure becomes an ApiError carrying the server's
// error code, so UI code can branch on `error.code` instead of parsing text.
export class ApiError extends Error {
  constructor(status, body) {
    super(body?.error?.message ?? `Request failed (${status})`);
    this.status = status;
    this.code = body?.error?.code ?? 'UNKNOWN';
    this.details = body?.error?.details ?? [];
  }
}

export async function api(path, { method = 'GET', body } = {}) {
  let res;
  try {
    res = await fetch(`/api${path}`, {
      method,
      credentials: 'same-origin',
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, {
      error: {
        code: 'NETWORK',
        message: 'Cannot reach the server. Check that the API is running.',
      },
    });
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data);
  return data;
}

// Turns server or Zod issues into { fieldName: message } for forms.
export function fieldErrors(issues = []) {
  const out = {};
  for (const { field, path, message } of issues) {
    const key = field ?? path?.join('.');
    if (key && !out[key]) out[key] = message;
  }
  return out;
}
