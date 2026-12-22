import { useEffect } from 'react';

const isTypingTarget = (el) =>
  el instanceof HTMLElement &&
  (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName));

/**
 * Global keyboard shortcuts. `map` is { 'mod+k': fn, 'j': fn, '?': fn }.
 *
 * Plain-letter shortcuts are ignored while the user is typing, so `j` in a note stays
 * the letter j. Modifier shortcuts still fire, because ⌘K has to work from the search
 * box too.
 */
export function useHotkeys(map, { enabled = true } = {}) {
  useEffect(() => {
    if (!enabled) return;
    const onKeyDown = (event) => {
      const mod = event.metaKey || event.ctrlKey;
      const key = event.key.toLowerCase();
      const combo = mod ? `mod+${key}` : key;
      const handler = map[combo];
      if (!handler) return;
      if (!mod && isTypingTarget(event.target)) return;
      event.preventDefault();
      handler(event);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [map, enabled]);
}
