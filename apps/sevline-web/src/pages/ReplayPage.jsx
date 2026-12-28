import { ArrowLeft, History } from 'lucide-react';
import { Link, useParams } from 'react-router';
import { useReplay } from '../api/replays.js';
import { RunPanel } from '../components/agent/InvestigationPanel.jsx';
import { ReplayControls } from '../components/replay/ReplayControls.jsx';
import { useReplayPlayer } from '../components/replay/useReplayPlayer.js';
import { formatElapsed } from '../lib/format.js';
import { Button, EmptyState, SeverityBadge, Skeleton, Time } from '../ui/index.js';

/**
 * One recorded run, played back.
 *
 * The page is thin on purpose. Everything below the transport is the live incident page's own
 * investigation panel, fed by the same reducer from the same events — so what a viewer sees
 * here is what the responder saw, in the order they saw it, rather than a second rendering of
 * the same facts that could quietly disagree with the first.
 *
 * There is no approval card and no timeline beside it: a replay is a record, and offering a
 * button that cannot act would be worse than not offering one. The approval, the decision and
 * who made it all appear inside the panel's verdict, where they are facts rather than offers.
 */
export function ReplayPage() {
  const { id } = useParams();
  const { data, error, isPending } = useReplay(id);

  if (isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-72" />
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-96 w-full" />
      </div>
    );
  }

  if (error) {
    return (
      <EmptyState
        icon={History}
        title={
          error.message === 'missing'
            ? 'There is no recording with that name.'
            : 'Could not load this recording.'
        }
        hint="It may have been deleted, or hidden from the demo list."
        action={
          <Button asChild>
            <Link to="/replays">
              <ArrowLeft className="size-3.5" strokeWidth={1.5} aria-hidden />
              All replays
            </Link>
          </Button>
        }
        className="panel px-4"
      />
    );
  }

  // Keyed by the recording: a different replay is a different player, with its clock at zero,
  // rather than a player reset by an effect.
  return <Player key={data.id} replay={data} />;
}

function Player({ replay }) {
  const player = useReplayPlayer(replay);

  return (
    <div className="space-y-4">
      <header className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <Link
            to="/replays"
            className="meta text-subtle underline-offset-2 hover:text-ink hover:underline"
          >
            Replays
          </Link>
          <span className="text-subtle">/</span>
          <span className="mono text-sm text-ink">{replay.incident || replay.id}</span>
          <SeverityBadge severity={replay.severity} />
          <span className="rounded-sm border border-line-strong px-1.5 py-px text-2xs text-subtle">
            {replay.variant === 'single' ? 'Single agent' : 'Commander + 4 specialists'}
          </span>
        </div>
        <h1 className="text-xl font-medium tracking-[var(--tracking-title)] text-ink">
          {replay.title}
        </h1>
        <p className="text-xs text-muted">
          Recorded <Time value={replay.recordedAt} /> · ran for{' '}
          <span className="mono">{formatElapsed(replay.durationMs)}</span> · {replay.eventCount}{' '}
          events · <span className="mono">${replay.usd.toFixed(4)}</span>. Long waits are shortened
          for playback; the readout on the right shows the real time into the run.
        </p>
      </header>

      <ReplayControls player={player} />

      <RunPanel run={player.run} aiStatus={player.finished ? 'done' : 'investigating'} />
    </div>
  );
}

export default ReplayPage;
