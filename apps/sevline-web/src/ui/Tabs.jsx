import * as Primitive from '@radix-ui/react-tabs';
import cn from 'clsx';

export const Tabs = Primitive.Root;
export const TabsContent = ({ className, ...props }) => (
  <Primitive.Content
    className={cn('focus-visible:outline-none', className)}
    style={{ animation: 'fade-in var(--duration-fast) var(--ease-out)' }}
    {...props}
  />
);

export const TabsList = ({ className, ...props }) => (
  <Primitive.List
    className={cn('flex items-center gap-0.5 border-b border-line', className)}
    {...props}
  />
);

// Underline rather than a pill: it reads as navigation inside a panel instead of a
// second row of buttons competing with the page's real actions.
export const TabsTrigger = ({ className, count, children, ...props }) => (
  <Primitive.Trigger
    className={cn(
      'relative -mb-px inline-flex items-center gap-1.5 border-b-2 border-transparent px-2.5 py-1.5 text-sm font-medium text-muted',
      'transition-colors duration-(--duration-fast) ease-(--ease-out) hover:text-ink',
      'data-[state=active]:border-accent data-[state=active]:text-ink',
      className,
    )}
    {...props}
  >
    {children}
    {count != null && (
      <span className="mono rounded-sm bg-raised px-1 text-2xs text-muted">{count}</span>
    )}
  </Primitive.Trigger>
);
