import * as Primitive from '@radix-ui/react-tooltip';
import cn from 'clsx';

export const TooltipProvider = (props) => (
  // 400ms: long enough not to flicker while the pointer crosses a dense table,
  // short enough to feel immediate when someone stops on a timestamp.
  <Primitive.Provider delayDuration={400} skipDelayDuration={200} {...props} />
);

/**
 * Hover and focus hint. Never the only place information lives: a tooltip is
 * unreachable on touch, so it holds the absolute timestamp while the relative one
 * stays in the text (DESIGN.md §5).
 */
export function Tooltip({ content, children, side = 'top', mono = false }) {
  if (!content) return children;
  return (
    <Primitive.Root>
      <Primitive.Trigger asChild>{children}</Primitive.Trigger>
      <Primitive.Portal>
        <Primitive.Content
          side={side}
          sideOffset={6}
          className={cn(
            'z-50 max-w-xs rounded-[var(--radius-control)] border border-line-strong bg-raised px-2 py-1 text-xs text-ink shadow-[var(--shadow-float)]',
            mono && 'font-mono',
          )}
          style={{ animation: 'slide-up-in var(--duration-fast) var(--ease-out)' }}
        >
          {content}
          <Primitive.Arrow className="fill-raised" width={9} height={4} />
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}
