import { useEffect, useState } from 'react';

/**
 * A clock that ticks, for durations measured against "now".
 *
 * Reading `Date.now()` during render makes the component impure — the same props would
 * produce different output — and it also freezes: "Open for 12m" would stay 12m until
 * something else re-rendered the page. The interval is the external source the effect
 * subscribes to, and the state is set from its callback, never from the effect body.
 */
export function useNow(intervalMs = 30_000) {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);

  return now;
}
