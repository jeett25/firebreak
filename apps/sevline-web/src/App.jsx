import { lazy, Suspense } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router';
import { RequireAuth } from './auth/RequireAuth.jsx';
import { useAuth } from './auth/AuthContext.jsx';
import { AppShell } from './shell/AppShell.jsx';
import { RouteFallback } from './components/RouteFallback.jsx';

/* Route-level code splitting (DESIGN.md §6). The landing page carries the animation
   library and the marketing SVGs, and the incident detail page will carry the virtual
   list and charts; neither belongs in the bundle someone downloads to read a table. */
const LandingPage = lazy(() => import('./pages/LandingPage.jsx'));
const IncidentsPage = lazy(() => import('./pages/IncidentsPage.jsx'));
const IncidentPage = lazy(() => import('./pages/IncidentPage.jsx'));
const NewIncidentPage = lazy(() => import('./pages/NewIncidentPage.jsx'));
const LoginPage = lazy(() => import('./pages/LoginPage.jsx'));
const RegisterPage = lazy(() => import('./pages/RegisterPage.jsx'));
const EvalsPage = lazy(() => import('./pages/EvalsPage.jsx'));
const ReplaysPage = lazy(() => import('./pages/ReplaysPage.jsx'));
const ReplayPage = lazy(() => import('./pages/ReplayPage.jsx'));
const NotFoundPage = lazy(() => import('./pages/NotFoundPage.jsx'));

/**
 * `/` is the landing page for visitors and a redirect for anyone already signed in:
 * a returning responder wants the incident list, not the marketing copy.
 */
function Root() {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <RouteFallback />;
  if (user) return <Navigate to="/incidents" replace state={{ from: location.pathname }} />;
  return <LandingPage />;
}

export function App() {
  return (
    <Suspense fallback={<RouteFallback />}>
      <Routes>
        <Route path="/" element={<Root />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route element={<RequireAuth />}>
          <Route element={<AppShell />}>
            <Route path="/incidents" element={<IncidentsPage />} />
            <Route path="/incidents/new" element={<NewIncidentPage />} />
            <Route path="/incidents/:id" element={<IncidentPage />} />
            <Route path="/evals" element={<EvalsPage />} />
            <Route path="/replays" element={<ReplaysPage />} />
            <Route path="/replays/:id" element={<ReplayPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Route>
      </Routes>
    </Suspense>
  );
}
