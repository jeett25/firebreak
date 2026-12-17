import { useQueryClient } from '@tanstack/react-query';
import { FormError } from './FormError.jsx';

// A version conflict is not a failure the user caused, so it gets its own
// message and a one-click way to load what the other person changed.
export function MutationError({ mutation, incidentId }) {
  const qc = useQueryClient();
  const error = mutation.error;
  if (!error) return null;

  if (error.code === 'VERSION_CONFLICT') {
    return (
      <div role="alert" className="rounded border border-sev3/40 bg-sev3/5 px-3 py-2 text-sm">
        <p>Someone else updated this incident while you were working. Nothing was saved.</p>
        <button
          className="mt-1 font-medium underline underline-offset-2"
          onClick={() => {
            qc.invalidateQueries({ queryKey: ['incident', incidentId] });
            mutation.reset();
          }}
        >
          Load the latest version
        </button>
      </div>
    );
  }
  return <FormError error={error} />;
}
