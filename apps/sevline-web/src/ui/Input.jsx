import { forwardRef, useId } from 'react';
import cn from 'clsx';

const base =
  'w-full rounded-[var(--radius-control)] border border-line bg-sunken px-2.5 py-1.5 text-base text-ink ' +
  'placeholder:text-subtle transition-colors duration-(--duration-fast) ease-(--ease-out) ' +
  'hover:border-line-strong focus:border-accent focus:outline-none ' +
  'aria-invalid:border-sev1 aria-invalid:focus:border-sev1 disabled:opacity-50';

export const Input = forwardRef(function Input({ className, mono, ...props }, ref) {
  return <input ref={ref} className={cn(base, mono && 'font-mono', className)} {...props} />;
});

export const Textarea = forwardRef(function Textarea({ className, ...props }, ref) {
  return <textarea ref={ref} className={cn(base, 'min-h-20 resize-y', className)} {...props} />;
});

/**
 * Label, control, hint and error as one unit. The error is wired through
 * aria-describedby and aria-invalid, so the reason a field is red is announced and
 * not left to colour alone (DESIGN.md §5).
 */
export function Field({ label, hint, error, required, children, className }) {
  const id = useId();
  const describedBy = [error && `${id}-error`, hint && `${id}-hint`].filter(Boolean).join(' ');
  return (
    <div className={cn('grid gap-1.5', className)}>
      <label htmlFor={id} className="text-sm font-medium text-ink">
        {label}
        {required && <span className="ml-0.5 text-accent">*</span>}
      </label>
      {children({
        id,
        'aria-invalid': error ? true : undefined,
        'aria-describedby': describedBy || undefined,
      })}
      {hint && !error && (
        <p id={`${id}-hint`} className="text-xs text-subtle">
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} className="text-xs text-sev1">
          {error}
        </p>
      )}
    </div>
  );
}
