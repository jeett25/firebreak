import { createIncidentSchema } from '@sevline/shared';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { fieldErrors } from '../api/client.js';
import { useCreateIncident } from '../api/incidents.js';
import { FormError } from '../components/FormError.jsx';
import { IncidentFields, parseServices } from '../components/IncidentFields.jsx';
import { Button } from '../ui/Button.jsx';

export function NewIncidentPage() {
  const navigate = useNavigate();
  const create = useCreateIncident();
  const [values, setValues] = useState({ title: '', severity: '', services: '', description: '' });
  const [errors, setErrors] = useState({});

  function submit(e) {
    e.preventDefault();
    const parsed = createIncidentSchema.safeParse({
      ...values,
      services: parseServices(values.services),
      severity: values.severity || undefined,
    });
    if (!parsed.success) {
      const errs = fieldErrors(parsed.error.issues);
      if (!values.severity) errs.severity = 'Pick a severity';
      return setErrors(errs);
    }
    setErrors({});
    create.mutate(parsed.data, {
      onSuccess: ({ incident }) => navigate(`/incidents/${incident.id}`),
      onError: (err) => setErrors(fieldErrors(err.details)),
    });
  }

  return (
    <div className="max-w-2xl">
      <Link to="/incidents" className="text-sm text-muted hover:text-ink">
        Back to incidents
      </Link>
      <h1 className="mt-2 mb-1 text-xl font-semibold">Report an incident</h1>
      <p className="mb-5 text-sm text-muted">
        Report it as soon as you notice it. Details can be added as you learn more.
      </p>
      <form onSubmit={submit} className="panel space-y-4 p-5" noValidate>
        <IncidentFields values={values} onChange={setValues} errors={errors} />
        <FormError error={create.error} />
        <Button type="submit" variant="primary" size="md" loading={create.isPending}>
          {create.isPending ? 'Reporting…' : 'Report incident'}
        </Button>
      </form>
    </div>
  );
}

export default NewIncidentPage;
