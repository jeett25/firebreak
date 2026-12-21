import { loginSchema } from '@sevline/shared';
import { useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router';
import { fieldErrors } from '../api/client.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { FieldError, FormError } from '../components/FormError.jsx';
import { AuthShell } from './AuthShell.jsx';

const DEMO = [
  { email: 'priya@sevline.dev', label: 'Priya, responder' },
  { email: 'sam@sevline.dev', label: 'Sam, reporter' },
];

export function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [form, setForm] = useState({ email: '', password: '' });
  const [errors, setErrors] = useState({});
  const [error, setError] = useState(null);
  const [pending, setPending] = useState(false);

  if (user) return <Navigate to={location.state?.from ?? '/incidents'} replace />;

  async function submit(e) {
    e.preventDefault();
    const parsed = loginSchema.safeParse(form);
    setErrors(parsed.success ? {} : fieldErrors(parsed.error.issues));
    if (!parsed.success) return;

    setPending(true);
    setError(null);
    try {
      await login(parsed.data);
      navigate(location.state?.from ?? '/incidents', { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthShell title="Sign in">
      <form onSubmit={submit} className="space-y-3" noValidate>
        <div>
          <label htmlFor="email" className="label">
            Email
          </label>
          <input
            id="email"
            type="email"
            autoComplete="email"
            className="field"
            value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })}
            aria-invalid={Boolean(errors.email)}
          />
          <FieldError message={errors.email} />
        </div>
        <div>
          <label htmlFor="password" className="label">
            Password
          </label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            className="field"
            value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })}
            aria-invalid={Boolean(errors.password)}
          />
          <FieldError message={errors.password} />
        </div>
        <FormError error={error} />
        <button className="btn-primary w-full" disabled={pending}>
          {pending ? 'Signing in…' : 'Sign in'}
        </button>
      </form>

      <div className="mt-5 border-t border-line pt-4 text-sm">
        <p className="text-muted">Demo accounts (password sevline-demo):</p>
        <div className="mt-2 flex flex-wrap gap-2">
          {DEMO.map((d) => (
            <button
              key={d.email}
              type="button"
              className="btn-secondary"
              onClick={() => setForm({ email: d.email, password: 'sevline-demo' })}
            >
              {d.label}
            </button>
          ))}
        </div>
        <p className="mt-4 text-muted">
          New here?{' '}
          <Link to="/register" className="font-medium text-ink underline underline-offset-2">
            Create an account
          </Link>
        </p>
      </div>
    </AuthShell>
  );
}
