import { useCallback, useEffect, useRef, useState } from 'react';

// Far enough from the bottom that a trackpad's momentum scroll does not unpin the panel,
// close enough that one deliberate scroll up does.
const UNPIN_GAP = 48;

const reducedMotion = () =>
  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/**
 * Keeps a scroll container at the bottom while a run streams in, and gets out of the way
 * the moment the reader scrolls up to study something (DESIGN.md §5). Reading beats
 * following: an auto-scroll that drags the view away mid-sentence is worse than no
 * auto-scroll at all, which is why `pinned` is only ever set from a real scroll event or
 * from the jump control, never from an effect watching the data.
 */
export function useStickToBottom(signal) {
  const ref = useRef(null);
  const [pinned, setPinned] = useState(true);

  const onScroll = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    const gap = el.scrollHeight - el.scrollTop - el.clientHeight;
    setPinned(gap <= UNPIN_GAP);
  }, []);

  useEffect(() => {
    const el = ref.current;
    if (!el || !pinned) return;
    el.scrollTo({ top: el.scrollHeight, behavior: reducedMotion() ? 'auto' : 'smooth' });
  }, [signal, pinned]);

  const jumpToLatest = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior: reducedMotion() ? 'auto' : 'smooth' });
    setPinned(true);
  }, []);

  return { ref, pinned, onScroll, jumpToLatest };
}
