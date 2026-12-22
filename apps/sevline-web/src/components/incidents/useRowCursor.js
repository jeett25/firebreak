import { useCallback, useRef, useState } from 'react';

/**
 * The j/k cursor. It is held as an incident id rather than a row index, so it stays on
 * the same incident when the list refetches and reorders, and resolves to "nothing
 * selected" when that incident drops out of the current filter.
 *
 * Moving the cursor also moves DOM focus onto the row's link. That is what makes the
 * cursor real for assistive tech, and why Enter needs no handler of its own: the
 * focused element is a link, so the browser opens it. Routing Enter through the global
 * hotkeys instead would preventDefault on every button on the page.
 */
export function useRowCursor(items) {
  const [cursorId, setCursorId] = useState(null);
  const rowRefs = useRef(new Map());

  const focusRow = useCallback((id) => {
    const row = rowRefs.current.get(id);
    if (!row) return;
    row.querySelector('a')?.focus();
    row.scrollIntoView({ block: 'nearest' });
  }, []);

  const move = useCallback(
    (delta) => {
      if (items.length === 0) return;
      const current = items.findIndex((item) => item.id === cursorId);
      const next = current === -1 ? (delta > 0 ? 0 : items.length - 1) : current + delta;
      const clamped = Math.min(Math.max(next, 0), items.length - 1);
      const id = items[clamped].id;
      setCursorId(id);
      focusRow(id);
    },
    [items, cursorId, focusRow],
  );

  return { cursorId, setCursorId, rowRefs, move };
}
