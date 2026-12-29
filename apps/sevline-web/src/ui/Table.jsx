import cn from 'clsx';

/**
 * A dense data table. Hairline rows, no shadows, a sticky header, and a hover tint
 * rather than a hover shadow (DESIGN.md §2: borders for structure).
 */
export function Table({ className, children, ...props }) {
  return (
    // `overflow-x-auto`, not `overflow-hidden`: a table narrower than its content used to
    // have the overflowing columns clipped off with no way to reach them. Columns that can
    // be dropped are hidden at a breakpoint instead; this is the backstop for the rest.
    <div className="panel overflow-x-auto">
      <table className={cn('w-full border-collapse text-sm', className)} {...props}>
        {children}
      </table>
    </div>
  );
}

export const Thead = ({ className, ...props }) => (
  <thead
    className={cn('sticky top-0 z-10 bg-raised/95 backdrop-blur-[2px]', className)}
    {...props}
  />
);

export const Th = ({ className, align = 'left', ...props }) => (
  <th
    scope="col"
    className={cn(
      'meta border-b border-line px-3 py-2 font-medium',
      align === 'right' && 'text-right',
      className,
    )}
    {...props}
  />
);

export const Tbody = (props) => <tbody {...props} />;

export const Tr = ({ className, selected, interactive, ...props }) => (
  <tr
    data-selected={selected || undefined}
    className={cn(
      'border-b border-line/70 last:border-0',
      interactive &&
        'cursor-pointer transition-colors duration-(--duration-fast) hover:bg-raised/60',
      // The keyboard cursor (j/k) has to be visible without a mouse hover.
      'data-[selected]:bg-accent-soft data-[selected]:ring-1 data-[selected]:ring-accent/40 data-[selected]:ring-inset',
      className,
    )}
    {...props}
  />
);

export const Td = ({ className, align = 'left', ...props }) => (
  <td
    className={cn('px-3 py-2 align-middle', align === 'right' && 'text-right', className)}
    {...props}
  />
);
