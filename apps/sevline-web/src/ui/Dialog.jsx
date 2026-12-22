import * as Primitive from '@radix-ui/react-dialog';
import { X } from 'lucide-react';
import cn from 'clsx';
import { IconButton } from './Button.jsx';

// Radix handles the focus trap, the escape key, the scroll lock and aria-modal.
// Everything visual here is ours: hairline border, one float shadow, 180ms entrance.
export const Dialog = Primitive.Root;
export const DialogTrigger = Primitive.Trigger;
export const DialogClose = Primitive.Close;

export function DialogContent({ className, title, description, children, width = 'md' }) {
  return (
    <Primitive.Portal>
      <Primitive.Overlay
        className="fixed inset-0 z-50 bg-[#030710]/70 backdrop-blur-[1px]"
        style={{ animation: 'overlay-in var(--duration-base) var(--ease-out)' }}
      />
      <Primitive.Content
        className={cn(
          'fixed top-1/2 left-1/2 z-50 w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2',
          'rounded-[var(--radius-panel)] border border-line-strong bg-surface shadow-[var(--shadow-float)]',
          { sm: 'max-w-sm', md: 'max-w-md', lg: 'max-w-xl', xl: 'max-w-3xl' }[width],
          className,
        )}
        style={{ animation: 'dialog-in var(--duration-base) var(--ease-out)' }}
      >
        <div className="flex items-start justify-between gap-4 border-b border-line px-4 py-3">
          <div className="grid gap-0.5">
            <Primitive.Title className="text-md font-semibold text-ink">{title}</Primitive.Title>
            {description && (
              <Primitive.Description className="text-sm text-muted">
                {description}
              </Primitive.Description>
            )}
          </div>
          <Primitive.Close asChild>
            <IconButton label="Close" variant="ghost" size="sm" className="-mr-1">
              <X className="size-4" strokeWidth={1.5} aria-hidden />
            </IconButton>
          </Primitive.Close>
        </div>
        {children}
      </Primitive.Content>
    </Primitive.Portal>
  );
}

export const DialogBody = ({ className, ...props }) => (
  <div className={cn('px-4 py-3.5', className)} {...props} />
);

export const DialogFooter = ({ className, ...props }) => (
  <div
    className={cn('flex justify-end gap-2 border-t border-line bg-sunken/40 px-4 py-3', className)}
    {...props}
  />
);
