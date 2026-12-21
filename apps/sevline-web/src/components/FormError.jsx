export function FieldError({ message, id }) {
  if (!message) return null;
  return (
    <p id={id} className="mt-1 text-xs text-sev1">
      {message}
    </p>
  );
}

export function FormError({ error }) {
  if (!error) return null;
  return (
    <p role="alert" className="rounded border border-sev1/30 bg-sev1/5 px-3 py-2 text-sm text-sev1">
      {error.message}
    </p>
  );
}
