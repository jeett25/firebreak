import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { runReducer } from '../../api/useAgentRun.js';

/**
 * Playing a recorded run.
 *
 * The mechanism is deliberately thin: a recording is the same event stream the live page
 * receives, so playing it is applying those events to the same `runReducer`, in order, on a
 * clock the viewer controls. Nothing about the rendering knows it is looking at a recording.
 *
 * **Why the clock is not the original one.** A real run has long gaps in it — 150 seconds of
 * verification sampling, and up to two hours waiting for a human to approve something. Played
 * back faithfully, a replay is mostly a still image. So each gap between consecutive events is
 * capped at `MAX_GAP_MS` for playback purposes, and the page shows the *real* offset of the
 * event on screen beside the playback position. The compression is stated in the UI rather
 * than hidden: a demo that silently misrepresented how long an investigation took would be
 * making exactly the claim this project exists to measure.
 */
const MAX_GAP_MS = 1800;
export const SPEEDS = [0.5, 1, 2, 4];

/** The events with a playback timestamp each, and the total playback length. */
export function playbackTimeline(events, maxGapMs = MAX_GAP_MS) {
  let clock = 0;
  let previous = events.length ? events[0].offsetMs : 0;
  const timed = events.map((event) => {
    clock += Math.min(Math.max(0, event.offsetMs - previous), maxGapMs);
    previous = event.offsetMs;
    return { ...event, playMs: clock };
  });
  // A trailing beat, so the last event is on screen for a moment before the controls say
  // the replay has finished.
  return { timed, duration: clock + 600 };
}

const EMPTY = runReducer(undefined, { type: 'reset' });

export function useReplayPlayer(bundle) {
  const events = useMemo(() => bundle?.events ?? [], [bundle]);
  const { timed, duration } = useMemo(() => playbackTimeline(events), [events]);

  const [clock, setClock] = useState(0);
  // Autoplays, because the page exists to be watched. There is no effect resetting these
  // when a different recording is opened: the page mounts the player under the recording's
  // own key, so a new recording is a new player with a clock at zero. An effect that reset
  // state on a prop change would be the same thing written as a cascading render.
  const [playing, setPlaying] = useState(() => events.length > 0);
  const [speed, setSpeed] = useState(1);
  const frame = useRef(null);
  const last = useRef(0);

  useEffect(() => {
    if (!playing) return undefined;
    last.current = performance.now();
    const tick = (now) => {
      const dt = now - last.current;
      last.current = now;
      setClock((current) => {
        const next = current + dt * speed;
        if (next >= duration) {
          setPlaying(false);
          return duration;
        }
        return next;
      });
      frame.current = requestAnimationFrame(tick);
    };
    frame.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame.current);
  }, [playing, speed, duration]);

  // How many events have played. A binary search would be the tidy answer; a recorded run is
  // a few hundred events, so a filter is cheaper to read and costs nothing measurable.
  const index = useMemo(
    () => timed.filter((event) => event.playMs <= clock).length,
    [timed, clock],
  );
  const finished = index >= timed.length;

  const state = useMemo(() => {
    const applied = timed.slice(0, index).reduce(runReducer, EMPTY);
    if (!finished) return applied;
    // Two things the event log cannot carry on its own, both merged exactly when the ending
    // has played — the same instant the final `run` event lands.
    //
    //  - the escalation, which the graph records on the run but never publishes as an event.
    //  - the final cost. A run that paused for an approval resumed in a second process, whose
    //    meter started at zero, so recordings made before that was fixed end on a cost event
    //    reading $0.00. The run row's total is summed from `cost_events` and is right for
    //    every recording, old or new.
    const run = bundle?.run ?? {};
    return {
      ...applied,
      escalation: run.escalation ?? applied.escalation,
      cost: { ...applied.cost, ...(run.cost ?? {}) },
    };
  }, [timed, index, finished, bundle]);

  const seek = useCallback((ms) => setClock(Math.max(0, Math.min(duration, ms))), [duration]);

  const step = useCallback(
    (delta) => {
      setPlaying(false);
      const target = Math.max(0, Math.min(timed.length, index + delta));
      // Land a hair past the event, or the comparison above leaves it unplayed.
      seek(target === 0 ? 0 : (timed[target - 1]?.playMs ?? 0) + 1);
    },
    [index, timed, seek],
  );

  const toggle = useCallback(() => {
    setPlaying((on) => {
      if (!on && clock >= duration) setClock(0);
      return !on;
    });
  }, [clock, duration]);

  return {
    // What the panel renders. `connection` is what makes the panel order itself the way it
    // did on the night: live while the events are arriving, settled once they have.
    run: {
      ...state,
      connection: finished ? 'finished' : 'live',
      finished,
      reload: () => seek(0),
    },
    events: timed,
    index,
    clock,
    duration,
    playing,
    finished,
    speed,
    setSpeed,
    toggle,
    seek,
    step,
    // The real elapsed time at the current position, which is not the playback position.
    realMs: index > 0 ? timed[index - 1].offsetMs : 0,
  };
}
