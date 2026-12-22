import { AlertTriangle } from 'lucide-react';

export function FieldError({ message, id }) {
  if (!message) return null;
  return (
    <p id={id} className="mt-1 text-xs text-sev1">
      {message}
    </p>
  );
}

/**
 * A form-level failure. `message` overrides the error's own text, which is how the auth
 * pages turn an error code into a sentence that says what to do next; `children` holds
 * the recovery link when one exists.
 */
export function FormError({ error, message, children }) {
  if (!error) return null;
  return (
    <div
      role="alert"
      className="flex animate-[fade-in_var(--duration-base)_var(--ease-out)] gap-2.5 rounded-[var(--radius-control)] border border-sev1/40 bg-sev1/8 px-3 py-2.5 text-sm text-ink"
    >
      <AlertTriangle className="mt-px size-4 shrink-0 text-sev1" strokeWidth={1.5} aria-hidden />
      <div className="min-w-0">
        <p>{message ?? error.message}</p>
        {children}
      </div>
    </div>
  );
}
