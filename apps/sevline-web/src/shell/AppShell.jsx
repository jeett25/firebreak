import {
  Activity,
  ChevronRight,
  FlaskConical,
  History,
  Menu,
  Moon,
  Search,
  Settings,
  Sun,
} from 'lucide-react';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import { useCallback, useMemo, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router';
import { useAuth } from '../auth/AuthContext.jsx';
import { Button, IconButton } from '../ui/Button.jsx';
import { Kbd } from '../ui/Kbd.jsx';
import { Tooltip, TooltipProvider } from '../ui/Tooltip.jsx';
import { ToastProvider } from '../ui/Toast.jsx';
import { CommandPalette } from './CommandPalette.jsx';
import { ShortcutsDialog } from './ShortcutsDialog.jsx';
import { useHotkeys } from './useHotkeys.js';
import { useTheme } from './theme.jsx';

// These arrive in later sessions. They are shown disabled rather than
// hidden, so the shape of the product is visible and nothing moves when they land.
const NAV = [
  { to: '/incidents', label: 'Incidents', icon: Activity },
  { to: '/evals', label: 'Evals', icon: FlaskConical },
  { to: '/replays', label: 'Replays', icon: History },
  {
    to: '/settings',
    label: 'Settings',
    icon: Settings,
    soon: 'Service tokens, action catalog and notification targets.',
  },
];

export function AppShell() {
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const { theme, toggle } = useTheme();
  const navigate = useNavigate();

  // `g i` is a two-key sequence, so `g` arms it and the next key decides.
  const [pendingG, setPendingG] = useState(false);

  const hotkeys = useMemo(
    () => ({
      'mod+k': () => setPaletteOpen(true),
      '?': () => setShortcutsOpen(true),
      t: toggle,
      c: () => navigate('/incidents/new'),
      g: () => {
        setPendingG(true);
        setTimeout(() => setPendingG(false), 1200);
      },
      i: () => {
        if (pendingG) {
          setPendingG(false);
          navigate('/incidents');
        }
      },
    }),
    [navigate, toggle, pendingG],
  );
  useHotkeys(hotkeys);

  const openPalette = useCallback(() => setPaletteOpen(true), []);

  return (
    <TooltipProvider>
      <ToastProvider>
        <div className="flex min-h-screen">
          <Sidebar />
          <div className="flex min-w-0 flex-1 flex-col">
            <TopBar
              theme={theme}
              onToggleTheme={toggle}
              onOpenPalette={openPalette}
              onOpenNav={() => setNavOpen(true)}
            />
            <main className="min-w-0 flex-1 px-4 py-4 sm:px-5 sm:py-5">
              <Outlet />
            </main>
          </div>
        </div>
        <MobileNav open={navOpen} onOpenChange={setNavOpen} />
        <CommandPalette
          open={paletteOpen}
          onOpenChange={setPaletteOpen}
          onShowShortcuts={() => setShortcutsOpen(true)}
        />
        <ShortcutsDialog open={shortcutsOpen} onOpenChange={setShortcutsOpen} />
      </ToastProvider>
    </TooltipProvider>
  );
}

function Sidebar() {
  return (
    <aside className="sticky top-0 hidden h-screen w-52 shrink-0 flex-col border-r border-line bg-surface sm:flex">
      <Link
        to="/incidents"
        className="flex h-13 items-center gap-2 border-b border-line px-4 text-md font-semibold tracking-tight"
      >
        <Flame />
        Firebreak
      </Link>
      <NavList />
      <div className="mt-auto border-t border-line p-3">
        <p className="text-2xs text-subtle">
          Sevline is the system of record.
          <br />
          Firebreak investigates; a human approves.
        </p>
      </div>
    </aside>
  );
}

const itemClass = ({ isActive }) =>
  [
    'flex items-center gap-2.5 rounded-[var(--radius-control)] px-2.5 py-2 text-sm transition-colors duration-(--duration-fast)',
    isActive ? 'bg-accent-soft font-medium text-ink' : 'text-muted hover:bg-raised hover:text-ink',
  ].join(' ');

/**
 * The navigation itself, shared by the sidebar and the mobile drawer so the two can
 * never drift apart.
 *
 * `onNavigate` closes the drawer after a tap. In the sidebar there is nothing to close,
 * so it is left undefined. Tooltips are suppressed in the drawer: a tooltip needs a
 * hover, and a touch screen has none, so the explanation is rendered as plain text there.
 */
function NavList({ onNavigate, tooltips = true }) {
  return (
    <nav className="flex flex-col gap-0.5 p-2">
      {NAV.map(({ to, label, icon: Icon, soon }) => {
        if (soon) {
          const item = (
            <span
              tabIndex={0}
              aria-disabled="true"
              className="flex cursor-default items-center gap-2.5 rounded-[var(--radius-control)] px-2.5 py-2 text-sm text-subtle/70"
            >
              <Icon className="size-4" strokeWidth={1.5} aria-hidden />
              {label}
              <span className="meta ml-auto rounded-sm border border-line px-1 py-px text-subtle/60">
                Soon
              </span>
            </span>
          );
          return tooltips ? (
            <Tooltip key={to} content={soon} side="right">
              {item}
            </Tooltip>
          ) : (
            <span key={to} className="grid">
              {item}
              <span className="px-2.5 pb-1 text-2xs text-subtle/70">{soon}</span>
            </span>
          );
        }
        return (
          <NavLink key={to} to={to} onClick={onNavigate} className={itemClass}>
            <Icon className="size-4" strokeWidth={1.5} aria-hidden />
            {label}
          </NavLink>
        );
      })}
    </nav>
  );
}

/**
 * The same navigation as a left drawer, for screens below `sm` where the sidebar is
 * hidden. Radix gives us the focus trap, the escape key and the scroll lock; without
 * this there is no way to leave the current page on a phone except the browser's own
 * back button.
 */
function MobileNav({ open, onOpenChange }) {
  const close = useCallback(() => onOpenChange(false), [onOpenChange]);
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay
          className="fixed inset-0 z-50 bg-[#030710]/70 backdrop-blur-[1px] sm:hidden"
          style={{ animation: 'overlay-in var(--duration-base) var(--ease-out)' }}
        />
        <DialogPrimitive.Content
          className="fixed inset-y-0 left-0 z-50 flex w-60 max-w-[80vw] flex-col border-r border-line-strong bg-surface shadow-[var(--shadow-float)] sm:hidden"
          style={{ animation: 'slide-in-left var(--duration-base) var(--ease-out)' }}
        >
          <DialogPrimitive.Title className="flex h-13 items-center gap-2 border-b border-line px-4 text-md font-semibold tracking-tight">
            <Flame />
            Firebreak
          </DialogPrimitive.Title>
          <DialogPrimitive.Description className="sr-only">
            Main sections of the application.
          </DialogPrimitive.Description>
          <NavList onNavigate={close} tooltips={false} />
          <div className="mt-auto border-t border-line p-3">
            <p className="text-2xs text-subtle">
              Sevline is the system of record.
              <br />
              Firebreak investigates; a human approves.
            </p>
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

/**
 * One breadcrumb's text.
 *
 * The last segment of a URL is an identifier, not a word, so capitalising it produces things
 * like "Payment-flag-approved". An incident's id is a Mongo ObjectId and a replay's is a slug,
 * and neither is worth showing: both pages carry the real title in their own header.
 */
function crumbLabel(crumb, parent) {
  if (/^[a-f0-9]{24}$/.test(crumb)) return 'Incident';
  if (parent === 'replays') return 'Replay';
  return capitalise(crumb);
}

function TopBar({ theme, onToggleTheme, onOpenPalette, onOpenNav }) {
  const { user, logout } = useAuth();
  const { pathname } = useLocation();
  const crumbs = pathname.split('/').filter(Boolean);

  return (
    <header className="sticky top-0 z-30 flex h-13 items-center gap-2 border-b border-line bg-canvas/85 px-4 backdrop-blur-sm sm:gap-3 sm:px-5">
      {/* Below `sm` the sidebar is hidden, so this is the only way to reach the other
          sections. It is the first thing in the tab order, where a nav toggle belongs. */}
      <IconButton label="Open navigation" variant="ghost" onClick={onOpenNav} className="sm:hidden">
        <Menu className="size-4.5" strokeWidth={1.5} aria-hidden />
      </IconButton>
      <nav
        aria-label="Breadcrumb"
        className="flex min-w-0 items-center gap-1.5 overflow-hidden text-sm"
      >
        {crumbs.map((crumb, i) => (
          <span key={i} className="flex items-center gap-1.5">
            {i > 0 && <ChevronRight className="size-3 text-subtle" strokeWidth={1.5} aria-hidden />}
            <span className={i === crumbs.length - 1 ? 'text-ink' : 'text-muted'}>
              {crumbLabel(crumb, crumbs[i - 1])}
            </span>
          </span>
        ))}
      </nav>

      <div className="ml-auto flex items-center gap-2">
        {/* A button, not an input: the real search lives in the palette, and two search
            boxes on one screen is one too many. */}
        <Button
          variant="secondary"
          onClick={onOpenPalette}
          className="hidden gap-2 text-muted md:inline-flex"
        >
          <Search className="size-3.5" strokeWidth={1.5} aria-hidden />
          Search
          <Kbd className="ml-1">⌘K</Kbd>
        </Button>
        {/* There is no room for the label or the shortcut hint on a phone, and no
            keyboard to press ⌘K on either, so the icon alone opens the same palette. */}
        <IconButton label="Search" variant="ghost" onClick={onOpenPalette} className="md:hidden">
          <Search className="size-4" strokeWidth={1.5} aria-hidden />
        </IconButton>
        <Tooltip content={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}>
          <IconButton label="Toggle theme" variant="ghost" onClick={onToggleTheme}>
            {theme === 'dark' ? (
              <Sun className="size-4" strokeWidth={1.5} aria-hidden />
            ) : (
              <Moon className="size-4" strokeWidth={1.5} aria-hidden />
            )}
          </IconButton>
        </Tooltip>
        <div className="flex items-center gap-2 border-l border-line pl-2 sm:pl-3">
          <div className="hidden text-right leading-tight md:block">
            <div className="text-sm text-ink">{user.name}</div>
            <div className="text-2xs text-subtle">{user.role}</div>
          </div>
          <Button variant="ghost" size="sm" onClick={logout}>
            Sign out
          </Button>
        </div>
      </div>
    </header>
  );
}

const capitalise = (s) => s.charAt(0).toUpperCase() + s.slice(1);

// The mark: a firebreak is a gap cut to stop a fire spreading, so it is a broken line.
export function Flame({ className = 'size-4.5' }) {
  return (
    <svg viewBox="0 0 20 20" className={className} aria-hidden fill="none">
      <path
        d="M10 1.5c0 2.6-3.2 3.6-3.2 6.6a3.2 3.2 0 0 0 6.4 0c0-1.2-.6-2-1.2-2.8"
        stroke="var(--c-accent)"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
      <path
        d="M2.5 13.5h4.2M13.3 13.5h4.2"
        stroke="var(--c-ink)"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
      <path
        d="M2.5 17h2.6M8.2 17h3.6M14.9 17h2.6"
        stroke="var(--c-muted)"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}
