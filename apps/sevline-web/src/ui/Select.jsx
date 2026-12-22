import * as Primitive from '@radix-ui/react-select';
import { Check, ChevronDown } from 'lucide-react';
import cn from 'clsx';

/**
 * A styled native-feeling select built on Radix, so the popup is keyboard navigable
 * and typeahead works. `options` is [{ value, label }]; `placeholder` shows when the
 * value is undefined, which is how the incident filters express "any".
 */
export function Select({ value, onValueChange, options, placeholder = 'Any', className, label }) {
  return (
    <Primitive.Root value={value} onValueChange={onValueChange}>
      <Primitive.Trigger
        aria-label={label}
        className={cn(
          'inline-flex h-7 items-center justify-between gap-1.5 rounded-[var(--radius-control)] border border-line bg-sunken px-2 text-sm text-ink',
          'transition-colors duration-(--duration-fast) hover:border-line-strong focus:border-accent focus:outline-none',
          'data-[placeholder]:text-subtle',
          className,
        )}
      >
        <Primitive.Value placeholder={placeholder} />
        <Primitive.Icon>
          <ChevronDown className="size-3.5 text-subtle" strokeWidth={1.5} aria-hidden />
        </Primitive.Icon>
      </Primitive.Trigger>
      <Primitive.Portal>
        <Primitive.Content
          position="popper"
          sideOffset={4}
          className="z-50 min-w-(--radix-select-trigger-width) overflow-hidden rounded-[var(--radius-panel)] border border-line-strong bg-raised shadow-[var(--shadow-float)]"
          style={{ animation: 'slide-up-in var(--duration-fast) var(--ease-out)' }}
        >
          <Primitive.Viewport className="p-1">
            {options.map((option) => (
              <Primitive.Item
                key={option.value}
                value={option.value}
                className="flex cursor-pointer items-center justify-between gap-3 rounded-[var(--radius-control)] px-2 py-1 text-sm text-muted outline-none select-none data-[highlighted]:bg-accent-soft data-[highlighted]:text-ink data-[state=checked]:text-ink"
              >
                <Primitive.ItemText>{option.label}</Primitive.ItemText>
                <Primitive.ItemIndicator>
                  <Check className="size-3.5 text-accent" strokeWidth={2} aria-hidden />
                </Primitive.ItemIndicator>
              </Primitive.Item>
            ))}
          </Primitive.Viewport>
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}
