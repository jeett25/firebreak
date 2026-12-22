import { registerSchema } from '@sevline/shared';
import { useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router';
import { fieldErrors } from '../api/client.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { authErrorMessage, showsBanner } from '../components/auth/authErrors.js';
import { FormError } from '../components/FormError.jsx';
import { Button, Field, Input } from '../ui/index.js';
import { AuthShell, AuthSwitch } from './AuthShell.jsx';

const MIN_PASSWORD = 8;

export function RegisterPage() {
  const { user, register } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: '', email: '', password: '' });
  const [errors, setErrors] = useState({});
  const [error, setError] = useState(null);
  const [pending, setPending] = useState(false);

  if (user) return <Navigate to="/incidents" replace />;

  // Derived, so the hint tracks typing without an effect writing state back.
  const short = MIN_PASSWORD - form.password.length;
  const passwordHint =
    form.password.length === 0
      ? `At least ${MIN_PASSWORD} characters.`
      : short > 0
        ? `${short} more character${short === 1 ? '' : 's'} to go.`
        : 'Long enough.';

  const set = (patch) => setForm((prev) => ({ ...prev, ...patch }));

  async function submit(e) {
    e.preventDefault();
    if (pending) return;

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
    <AuthShell
      title="Create an account"
      intro="One account covers Sevline and Firebreak."
      footer={<AuthSwitch to="/login" prompt="Already have an account?" action="Sign in" />}
    >
      <form onSubmit={submit} noValidate className="grid gap-4">
        <Field label="Name" hint="2 to 60 characters." error={errors.name} required>
          {(props) => (
            <Input
              {...props}
              type="text"
              autoComplete="name"
              value={form.name}
              onChange={(e) => set({ name: e.target.value })}
            />
          )}
        </Field>

        <Field label="Work email" error={errors.email} required>
          {(props) => (
            <Input
              {...props}
              type="email"
              autoComplete="email"
              autoFocus
              value={form.email}
              onChange={(e) => set({ email: e.target.value })}
            />
          )}
        </Field>

        <Field label="Password" hint={passwordHint} error={errors.password} required>
          {(props) => (
            <Input
              {...props}
              type="password"
              autoComplete="new-password"
              value={form.password}
              onChange={(e) => set({ password: e.target.value })}
            />
          )}
        </Field>

        <section className="rounded-[var(--radius-panel)] border border-line bg-sunken px-3 py-2.5">
          <p className="meta">Role</p>
          <p className="mt-1.5 text-xs text-muted">
            Sign-ups are always created as <span className="mono text-ink">reporter</span>: you can
            open incidents and add notes. Responder access — commanding an incident and approving
            Firebreak&apos;s actions — is granted by your team, never claimed here.
          </p>
        </section>

        {showsBanner(error, errors) && (
          <FormError error={error} message={authErrorMessage(error)}>
            {error.code === 'EMAIL_TAKEN' && (
              <p className="mt-1 text-xs">
                <Link to="/login" className="text-accent underline-offset-4 hover:underline">
                  Go to sign in
                </Link>
              </p>
            )}
          </FormError>
        )}

        <Button type="submit" variant="primary" size="lg" loading={pending} className="w-full">
          {pending ? 'Creating account' : 'Create account'}
        </Button>
      </form>
    </AuthShell>
  );
}

export default RegisterPage;
