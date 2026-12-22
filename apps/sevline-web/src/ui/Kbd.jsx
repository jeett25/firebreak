import cn from 'clsx';

// Shortcut keys, drawn as keys. Mono so ⌘K and j/k line up with the rest of the
// monospace chrome.
export function Kbd({ className, children }) {
  return (
    <kbd
      className={cn(
        'inline-flex h-4.5 min-w-4.5 items-center justify-center rounded border border-line-strong bg-sunken px-1 font-mono text-2xs text-muted',
        className,
      )}
    >
      {children}
    </kbd>
  );
}
