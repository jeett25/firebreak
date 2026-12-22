import { Slot, Slottable } from '@radix-ui/react-slot';
import { Loader2 } from 'lucide-react';
import cn from 'clsx';

// Variants carry meaning, not decoration: `primary` is the one action a screen wants,
// `danger` is destructive, `ghost` is chrome. Coral appears only on `primary`.
const VARIANTS = {
  primary: 'bg-accent text-accent-ink hover:bg-accent-hover active:brightness-95',
  secondary:
    'border border-line-strong bg-raised text-ink hover:border-accent/50 hover:bg-raised/70',
  ghost: 'text-muted hover:bg-raised hover:text-ink',
  danger: 'border border-sev1/60 bg-sev1/10 text-sev1 hover:bg-sev1/20',
  link: 'text-accent underline-offset-4 hover:underline px-0',
};

const SIZES = {
  xs: 'h-6 gap-1 px-1.5 text-xs',
  sm: 'h-7 gap-1.5 px-2.5 text-sm',
  md: 'h-8 gap-1.5 px-3 text-base',
  lg: 'h-10 gap-2 px-4 text-md',
};

export function Button({
  variant = 'secondary',
  size = 'sm',
  loading = false,
  asChild = false,
  className,
  children,
  disabled,
  ...props
}) {
  const Comp = asChild ? Slot : 'button';
  return (
    <Comp
      // aria-busy, not a swapped label: screen readers announce the state without the
      // button's name changing underneath the user mid-press.
      aria-busy={loading || undefined}
      disabled={disabled || loading}
      className={cn(
        'inline-flex shrink-0 items-center justify-center rounded-[var(--radius-control)] font-medium whitespace-nowrap',
        'transition-[background-color,border-color,color,opacity] duration-(--duration-fast) ease-(--ease-out)',
        'disabled:pointer-events-none disabled:opacity-45',
        VARIANTS[variant],
        SIZES[size],
        className,
      )}
      {...props}
    >
      {loading && <Loader2 className="size-3.5 animate-spin" aria-hidden />}
      {/* Slottable tells Slot which child to merge onto when `asChild` is set. Without it
          Slot sees two children (the spinner and the link) and refuses to render at all,
          so every `asChild` button crashes the page. Under a plain button it is a no-op. */}
      <Slottable>{children}</Slottable>
    </Comp>
  );
}

// A square button for an icon alone. `label` is required: an icon with no accessible
// name is invisible to a screen reader.
export function IconButton({ label, size = 'sm', className, children, ...props }) {
  return (
    <Button
      aria-label={label}
      size={size}
      className={cn('px-0', size === 'xs' ? 'w-6' : size === 'sm' ? 'w-7' : 'w-8', className)}
      {...props}
    >
      {children}
    </Button>
  );
}
