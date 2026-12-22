import { useId, useRef, useState } from 'react';
import { Check, ChevronRight, Copy } from 'lucide-react';
import { IconButton } from '../../ui/index.js';
import { ResultPreview } from './ResultPreview.jsx';
import { formatMs } from './agentMeta.js';

/**
 * One MCP tool call, collapsed by default. A run makes a lot of these and the panel is a
 * summary before it is a transcript, so the closed row carries only what decides whether
 * to open it: which server, which tool, how long it took. Open, it shows the exact query
 * — selectable, in mono, unwrapped — because the first thing a responder does with an
 * agent's PromQL is run it themselves.
 */
export function ToolCall({ call }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const copyTimer = useRef(null);
  const bodyId = useId();

  const copy = () => {
    navigator.clipboard?.writeText(call.query).then(
      () => {
        setCopied(true);
        clearTimeout(copyTimer.current);
        copyTimer.current = setTimeout(() => setCopied(false), 1400);
      },
      () => {},
    );
  };

  return (
    <li className="rounded-[var(--radius-control)] border border-line bg-canvas/60">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={bodyId}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2 px-2 py-1.5 text-left transition-colors duration-(--duration-fast) ease-(--ease-out) hover:bg-raised/60"
      >
        <ChevronRight
          className="size-4 shrink-0 text-subtle transition-transform duration-(--duration-fast) ease-(--ease-out)"
          strokeWidth={1.5}
          style={{ transform: open ? 'rotate(90deg)' : undefined }}
          aria-hidden
        />
        <span className="mono truncate text-xs text-ink">{call.tool}</span>
        <span className="mono truncate text-2xs text-subtle">{call.server}</span>
        <span className="mono ml-auto shrink-0 text-2xs text-muted">
          {formatMs(call.durationMs)}
        </span>
      </button>

      {open && (
        <div
          id={bodyId}
          className="space-y-2.5 border-t border-line px-2 py-2"
          style={{ animation: 'slide-up-in var(--duration-base) var(--ease-out)' }}
        >
          <div>
            <div className="mb-1 flex items-center justify-between gap-2">
              <span className="meta">query</span>
              <IconButton
                label={copied ? 'Query copied' : 'Copy query'}
                variant="ghost"
                size="xs"
                onClick={copy}
              >
                {copied ? (
                  <Check className="size-3.5 text-st-resolved" strokeWidth={1.5} aria-hidden />
                ) : (
                  <Copy className="size-3.5" strokeWidth={1.5} aria-hidden />
                )}
              </IconButton>
            </div>
            <pre className="mono overflow-x-auto rounded-[var(--radius-control)] bg-sunken p-2 text-2xs leading-relaxed whitespace-pre text-ink select-text">
              {call.query}
            </pre>
          </div>
          <ResultPreview result={call.result} />
        </div>
      )}
    </li>
  );
}
