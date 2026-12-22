import { useQuery } from '@tanstack/react-query';
import { Command } from 'cmdk';
import {
  Activity,
  CircleDot,
  Moon,
  Plus,
  Search,
  Sun,
  Keyboard as KeyboardIcon,
  LogOut,
} from 'lucide-react';
import { useCallback, useState } from 'react';
import { useNavigate } from 'react-router';
import { api } from '../api/client.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { SeverityBadge } from '../ui/Badge.jsx';
import { Kbd } from '../ui/Kbd.jsx';
import { useTheme } from './theme.jsx';

/**
 * ⌘K. Three groups: jump to an incident (searched on the server), go somewhere, and
 * act. The incident search runs only while the palette is open and the query is two
 * characters or more, so opening the palette costs nothing.
 */
export function CommandPalette({ open, onOpenChange, onShowShortcuts }) {
  const [query, setQuery] = useState('');
  const navigate = useNavigate();
  const { theme, toggle } = useTheme();
  const { logout } = useAuth();

  // Reset on close rather than in an effect: the state change belongs to the event
  // that closed the palette, so there is no second render pass to clean up after.
  const handleOpenChange = useCallback(
    (next) => {
      if (!next) setQuery('');
      onOpenChange(next);
    },
    [onOpenChange],
  );

  const search = useQuery({
    queryKey: ['palette', query],
    queryFn: () => api(`/incidents?q=${encodeURIComponent(query)}&limit=6`),
    enabled: open && query.trim().length >= 2,
    staleTime: 15_000,
  });

  const go = (to) => {
    handleOpenChange(false);
    navigate(to);
  };

  return (
    <Command.Dialog
      open={open}
      onOpenChange={handleOpenChange}
      label="Command palette"
      // cmdk filters client-side by default; incident results come pre-filtered from
      // the server, so turning it off stops it hiding matches it does not understand.
      shouldFilter={false}
      className="fixed top-[18vh] left-1/2 z-50 w-[calc(100vw-2rem)] max-w-lg -translate-x-1/2 overflow-hidden rounded-[var(--radius-panel)] border border-line-strong bg-surface shadow-[var(--shadow-float)]"
      overlayClassName="fixed inset-0 z-50 bg-[#030710]/70 backdrop-blur-[1px]"
    >
      <div className="flex items-center gap-2 border-b border-line px-3">
        <Search className="size-4 shrink-0 text-subtle" strokeWidth={1.5} aria-hidden />
        <Command.Input
          value={query}
          onValueChange={setQuery}
          placeholder="Search incidents, or jump to…"
          className="h-11 w-full bg-transparent text-base text-ink placeholder:text-subtle focus:outline-none"
        />
        <Kbd>esc</Kbd>
      </div>

      <Command.List className="max-h-80 overflow-y-auto p-1.5">
        <Command.Empty className="px-2.5 py-6 text-sm text-muted">
          {query.trim().length >= 2 ? 'No incident matches that.' : 'Type to search incidents.'}
        </Command.Empty>

        {search.data?.items?.length > 0 && (
          <Group heading="Incidents">
            {search.data.items.map((incident) => (
              <Item key={incident.id} onSelect={() => go(`/incidents/${incident.id}`)}>
                <span className="mono shrink-0 text-xs text-subtle">{incident.key}</span>
                <span className="truncate">{incident.title}</span>
                <SeverityBadge severity={incident.severity} className="ml-auto shrink-0" />
              </Item>
            ))}
          </Group>
        )}

        <Group heading="Go to">
          <Item onSelect={() => go('/incidents')} icon={CircleDot}>
            Incidents
          </Item>
          <Item onSelect={() => go('/incidents?status=open')} icon={Activity}>
            Open incidents
          </Item>
        </Group>

        <Group heading="Actions">
          <Item onSelect={() => go('/incidents/new')} icon={Plus} shortcut="c">
            Report an incident
          </Item>
          <Item
            onSelect={() => {
              toggle();
              handleOpenChange(false);
            }}
            icon={theme === 'dark' ? Sun : Moon}
          >
            Switch to {theme === 'dark' ? 'light' : 'dark'} theme
          </Item>
          <Item
            onSelect={() => {
              handleOpenChange(false);
              onShowShortcuts();
            }}
            icon={KeyboardIcon}
            shortcut="?"
          >
            Keyboard shortcuts
          </Item>
          <Item
            onSelect={() => {
              handleOpenChange(false);
              logout();
            }}
            icon={LogOut}
          >
            Sign out
          </Item>
        </Group>
      </Command.List>
    </Command.Dialog>
  );
}

const Group = ({ heading, children }) => (
  <Command.Group
    heading={heading}
    className="mb-1 last:mb-0 [&_[cmdk-group-heading]]:meta [&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5"
  >
    {children}
  </Command.Group>
);

const Item = ({ icon: Icon, shortcut, children, ...props }) => (
  <Command.Item
    className="flex cursor-pointer items-center gap-2.5 rounded-[var(--radius-control)] px-2.5 py-1.5 text-sm text-muted select-none data-[selected=true]:bg-accent-soft data-[selected=true]:text-ink"
    {...props}
  >
    {Icon && <Icon className="size-4 shrink-0 text-subtle" strokeWidth={1.5} aria-hidden />}
    {children}
    {shortcut && <Kbd className="ml-auto">{shortcut}</Kbd>}
  </Command.Item>
);
