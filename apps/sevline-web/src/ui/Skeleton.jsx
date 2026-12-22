import cn from 'clsx';

/**
 * A shape the size of the content that is coming, not a spinner. Reserving the space
 * is the point: the row heights below match the real table, so nothing jumps when the
 * data lands (DESIGN.md §5, and the "no layout shift" target in §6).
 */
export function Skeleton({ className, ...props }) {
  return (
    <div
      aria-hidden
      className={cn('rounded bg-raised', className)}
      style={{
        backgroundImage:
          'linear-gradient(90deg, transparent 0%, color-mix(in oklab, var(--c-line-strong) 45%, transparent) 50%, transparent 100%)',
        backgroundSize: '200% 100%',
        animation: 'shimmer 1.4s linear infinite',
      }}
      {...props}
    />
  );
}

export function SkeletonRows({ rows = 8, cols = 7 }) {
  return (
    <>
      {Array.from({ length: rows }, (_, r) => (
        <tr key={r} className="border-b border-line/70 last:border-0">
          {Array.from({ length: cols }, (_, c) => (
            <td key={c} className="px-3 py-2">
              <Skeleton
                className="h-3.5"
                style={{ width: `${[40, 85, 45, 60, 70, 55, 50][c % 7]}%` }}
              />
            </td>
          ))}
        </tr>
      ))}
    </>
  );
}
