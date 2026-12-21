import { registerSchema } from '@sevline/shared';
import { useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router';
import { fieldErrors } from '../api/client.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { FieldError, FormError } from '../components/FormError.jsx';
import { AuthShell } from './AuthShell.jsx';

const FIELDS = [
  ['name', 'Name', 'text', 'name'],
  ['email', 'Work email', 'email', 'email'],
  ['password', 'Password', 'password', 'new-password'],
];

export function RegisterPage() {
  const { user, register } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: '', email: '', password: '' });
  const [errors, setErrors] = useState({});
  const [error, setError] = useState(null);
  const [pending, setPending] = useState(false);

  if (user) return <Navigate to="/incidents" replace />;

  async function submit(e) {
    e.preventDefault();
    const parsed = registerSchema.safeParse(form);
    setErrors(parsed.success ? {} : fieldErrors(parsed.error.issues));
    if (!parsed.success) return;

    setPending(true);
    setError(null);
    try {
      await register(parsed.data);
      navigate('/incidents', { replace: true });
    } catch (err) {
      setErrors(fieldErrors(err.details));
      setError(err);
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthShell title="Create an account">
      <form onSubmit={submit} className="space-y-3" noValidate>
        {FIELDS.map(([key, label, type, autoComplete]) => (
          <div key={key}>
            <label htmlFor={key} className="label">
              {label}
            </label>
            <input
              id={key}
              type={type}
              autoComplete={autoComplete}
              className="field"
              value={form[key]}
              onChange={(e) => setForm({ ...form, [key]: e.target.value })}
              aria-invalid={Boolean(errors[key])}
            />
            <FieldError message={errors[key]} />
          </div>
        ))}
        <p className="text-xs text-muted">
          New accounts can report incidents and add notes. Responder access is granted by your team.
        </p>
        <FormError error={error} />
        <button className="btn-primary w-full" disabled={pending}>
          {pending ? 'Creating account…' : 'Create account'}
        </button>
      </form>
      <p className="mt-4 text-sm text-muted">
        Already have an account?{' '}
        <Link to="/login" className="font-medium text-ink underline underline-offset-2">
          Sign in
        </Link>
      </p>
    </AuthShell>
  );
}
