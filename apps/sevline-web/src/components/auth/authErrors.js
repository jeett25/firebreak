// Every failure a human can hit on these two forms, mapped to a sentence that says what
// to do next. The server's own message is the fallback, never a bare "something went wrong".
const MESSAGES = {
  INVALID_CREDENTIALS: 'That email and password don’t match an account. Check both and try again.',
  EMAIL_TAKEN: 'An account already exists for this email. Sign in instead.',
  VALIDATION_ERROR: 'Some details need fixing — see the fields above.',
  TOO_MANY_REQUESTS: 'Too many attempts from this address. Wait a minute, then try again.',
  NETWORK: 'Cannot reach the Sevline API. Check that the server is running, then try again.',
  UNAUTHORIZED: 'Your session ended. Sign in again to continue.',
};

export function authErrorMessage(error) {
  if (!error) return null;
  return MESSAGES[error.code] ?? error.message ?? 'The request failed. Try again.';
}

// VALIDATION_ERROR points at fields, so the banner would only repeat what is already
// printed under each input. Suppress it when at least one field took the blame.
export function showsBanner(error, errors) {
  if (!error) return false;
  return error.code !== 'VALIDATION_ERROR' || Object.keys(errors).length === 0;
}
