import { loginSchema } from '@sevline/shared';
import { useState } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router';
import { fieldErrors } from '../api/client.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { DEMO_PASSWORD, DemoAccounts } from '../components/auth/DemoAccounts.jsx';
import { authErrorMessage, showsBanner } from '../components/auth/authErrors.js';
import { FormError } from '../components/FormError.jsx';
import { Button, Field, Input, Kbd } from '../ui/index.js';
import { AuthShell, AuthSwitch } from './AuthShell.jsx';

export function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [form, setForm] = useState({ email: '', password: '' });
  const [errors, setErrors] = useState({});
  const [error, setError] = useState(null);
  const [pending, setPending] = useState(false);
  const [capsLock, setCapsLock] = useState(false);

  // RequireAuth sends the attempted path here; honour it so a deep link survives sign-in.
  const destination = location.state?.from ?? '/incidents';
  if (user) return <Navigate to={destination} replace />;

  const set = (patch) => setForm((prev) => ({ ...prev, ...patch }));

  async function submit(e) {
    e.preventDefault();
    if (pending) return;

    const parsed = loginSchema.safeParse(form);
    setErrors(parsed.success ? {} : fieldErrors(parsed.error.issues));
    if (!parsed.success) return;

    setPending(true);
    setError(null);
    try {
      await login(parsed.data);
      navigate(destination, { replace: true });
    } catch (err) {
      setErrors(fieldErrors(err.details));
      setError(err);
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthShell
      title="Sign in"
      intro="Sevline holds the incidents; Firebreak investigates them."
      footer={<AuthSwitch to="/register" prompt="No account yet?" action="Create one" />}
    >
      <form onSubmit={submit} noValidate className="grid gap-4">
        <Field label="Email" error={errors.email} required>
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

        <Field
          label="Password"
          error={errors.password}
          hint={capsLock ? 'Caps Lock is on.' : undefined}
          required
        >
          {(props) => (
            <Input
              {...props}
              type="password"
              autoComplete="current-password"
              value={form.password}
              onChange={(e) => set({ password: e.target.value })}
              // Checked on keydown rather than in an effect: the state can only be read
              // from a real keyboard event.
              onKeyDown={(e) => setCapsLock(e.getModifierState('CapsLock'))}
              onBlur={() => setCapsLock(false)}
            />
          )}
        </Field>

        {showsBanner(error, errors) && (
          <FormError error={error} message={authErrorMessage(error)}>
            {error.code === 'INVALID_CREDENTIALS' && (
              <p className="mt-1 text-xs text-muted">
                The demo account below always works if the API is seeded.
              </p>
            )}
          </FormError>
        )}

        <Button type="submit" variant="primary" size="lg" loading={pending} className="w-full">
          {pending ? 'Signing in' : 'Sign in'}
        </Button>

        <p className="flex items-center gap-1.5 text-xs text-subtle">
          <Kbd>↵</Kbd> submits from any field
        </p>
      </form>

      <div className="mt-6">
        <DemoAccounts
          disabled={pending}
          onPick={(email) => {
            set({ email, password: DEMO_PASSWORD });
            setErrors({});
            setError(null);
          }}
        />
      </div>
    </AuthShell>
  );
}

export default LoginPage;
