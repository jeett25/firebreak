import { Navigate, Outlet, useLocation } from 'react-router';
import { useAuth } from './AuthContext.jsx';

export function RequireAuth() {
  const { user, loading, loadError } = useAuth();
  const location = useLocation();

  if (loading) return <p className="p-8 text-sm text-muted">Loading…</p>;
  if (loadError) {
    return <p className="p-8 text-sm text-sev1">{loadError.message}</p>;
  }
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <Outlet />;
}
