import * as Primitive from '@radix-ui/react-toast';
import { AlertTriangle, Check, Info } from 'lucide-react';
import { createContext, useCallback, useContext, useMemo, useState } from 'react';
import cn from 'clsx';

const ToastContext = createContext(() => {});

/**
 * `const toast = useToast(); toast({ title, body, tone })`.
 * Kept out of the query layer on purpose: an error that belongs next to a field is
 * shown inline (DESIGN.md §5), and a toast is only for something that already
 * happened somewhere the user is no longer looking.
 */
export const useToast = () => useContext(ToastContext);

const TONES = {
  info: { icon: Info, color: 'text-tier1' },
  success: { icon: Check, color: 'text-st-resolved' },
  warning: { icon: AlertTriangle, color: 'text-sev2' },
  error: { icon: AlertTriangle, color: 'text-sev1' },
};

export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);

  const push = useCallback(({ title, body, tone = 'info', duration = 5000 }) => {
    setItems((current) => [...current, { id: crypto.randomUUID(), title, body, tone, duration }]);
  }, []);

  const dismiss = useCallback(
    (id) => setItems((current) => current.filter((item) => item.id !== id)),
    [],
  );

  const value = useMemo(() => push, [push]);

  return (
    <ToastContext.Provider value={value}>
      <Primitive.Provider swipeDirection="right">
        {children}
        {items.map((item) => {
          const { icon: Icon, color } = TONES[item.tone];
          return (
            <Primitive.Root
              key={item.id}
              duration={item.duration}
              onOpenChange={(open) => !open && dismiss(item.id)}
              className={cn(
                'flex items-start gap-2.5 rounded-[var(--radius-panel)] border border-line-strong bg-raised p-3 shadow-[var(--shadow-float)]',
                'data-[state=open]:animate-[slide-up-in_var(--duration-base)_var(--ease-out)]',
                'data-[swipe=move]:translate-x-(--radix-toast-swipe-move-x)',
              )}
            >
              <Icon className={cn('mt-px size-4 shrink-0', color)} strokeWidth={1.5} aria-hidden />
              <div className="grid gap-0.5">
                <Primitive.Title className="text-sm font-medium text-ink">
                  {item.title}
                </Primitive.Title>
                {item.body && (
                  <Primitive.Description className="text-sm text-muted">
                    {item.body}
                  </Primitive.Description>
                )}
              </div>
            </Primitive.Root>
          );
        })}
        <Primitive.Viewport className="fixed right-4 bottom-4 z-60 flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2 outline-none" />
      </Primitive.Provider>
    </ToastContext.Provider>
  );
}
