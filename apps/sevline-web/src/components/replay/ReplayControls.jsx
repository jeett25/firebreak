import { ChevronLeft, ChevronRight, Pause, Play, RotateCcw } from 'lucide-react';
import { Button, IconButton } from '../../ui/index.js';
import { formatElapsed } from '../../lib/format.js';
import { SPEEDS } from './useReplayPlayer.js';

/**
 * Transport for a recorded run: play, step, scrub, speed (DESIGN.md §4).
 *
 * The scrubber runs on playback time and the readout beside it states the *real* elapsed time
 * of the event on screen, because the two are not the same number — long waits are compressed
 * for playback (see `useReplayPlayer`). Showing both is the only honest way to compress them:
 * the position is where you are in the recording, the readout is where you are in the night.
 *
 * Sticky, because a replay is watched while scrolling the panel underneath it.
 */
export function ReplayControls({ player }) {
  const { playing, toggle, step, seek, clock, duration, index, events, speed, setSpeed, realMs } =
    player;
  const current = events[index - 1];

  return (
    <div className="panel sticky top-18 z-20 flex flex-wrap items-center gap-3 p-2.5">
      <div className="flex items-center gap-1">
        <IconButton
          label={playing ? 'Pause' : 'Play'}
          onClick={toggle}
          variant={playing ? 'secondary' : 'primary'}
        >
          {playing ? (
            <Pause className="size-4" strokeWidth={1.5} aria-hidden />
          ) : (
            <Play className="size-4" strokeWidth={1.5} aria-hidden />
          )}
        </IconButton>
        <IconButton label="Previous event" onClick={() => step(-1)} disabled={index === 0}>
          <ChevronLeft className="size-4" strokeWidth={1.5} aria-hidden />
        </IconButton>
        <IconButton label="Next event" onClick={() => step(1)} disabled={index >= events.length}>
          <ChevronRight className="size-4" strokeWidth={1.5} aria-hidden />
        </IconButton>
        <IconButton label="Back to the start" onClick={() => seek(0)}>
          <RotateCcw className="size-4" strokeWidth={1.5} aria-hidden />
        </IconButton>
      </div>

      <div className="flex min-w-60 flex-1 items-center gap-3">
        <input
          type="range"
          min={0}
          max={Math.max(1, Math.round(duration))}
          value={Math.round(clock)}
          onChange={(event) => seek(Number(event.target.value))}
          aria-label="Position in the recording"
          aria-valuetext={`event ${index} of ${events.length}`}
          className="h-1 w-full cursor-pointer appearance-none rounded-full bg-sunken accent-[var(--color-accent)]"
        />
        <span className="mono shrink-0 text-xs text-muted">
          {index}/{events.length}
        </span>
      </div>

      <div className="flex items-center gap-1" role="group" aria-label="Playback speed">
        {SPEEDS.map((option) => (
          <Button
            key={option}
            size="xs"
            variant={option === speed ? 'primary' : 'ghost'}
            aria-pressed={option === speed}
            onClick={() => setSpeed(option)}
            className="mono"
          >
            {option}&times;
          </Button>
        ))}
      </div>

      <p className="mono shrink-0 text-xs text-muted">
        <span className="text-ink">{formatElapsed(realMs)}</span> into the run
        {current ? ` · ${current.type}` : ''}
      </p>
    </div>
  );
}
