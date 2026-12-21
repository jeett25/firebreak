import { Link, NavLink, Outlet } from 'react-router';
import { useAuth } from '../auth/AuthContext.jsx';

export function Layout() {
  const { user, logout } = useAuth();
  return (
    <div className="min-h-screen">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-6 px-4">
          <Link to="/incidents" className="flex items-center gap-2 font-semibold">
            <img src="/favicon.svg" alt="" className="size-6" />
            Sevline
          </Link>
          <nav className="flex gap-4 text-sm">
            <NavLink
              to="/incidents"
              end
              className={({ isActive }) => (isActive ? 'font-medium' : 'text-muted hover:text-ink')}
            >
              Incidents
            </NavLink>
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm">
            <span>
              {user.name} <span className="text-muted">({user.role})</span>
            </span>
            <button onClick={logout} className="text-muted underline-offset-2 hover:underline">
              Sign out
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}
