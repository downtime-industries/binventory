import { ReactNode } from 'react';
import { cx } from '../../lib/cx';
import { Button } from './Button';

export const EmptyState = ({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) => (
  <div className="flex flex-col items-start gap-1 px-5 py-8">
    <p className="font-medium">{title}</p>
    {children && <p className="max-w-prose text-sm text-muted">{children}</p>}
    {action && <div className="mt-4">{action}</div>}
  </div>
);

export const ErrorState = ({ what, onRetry }: { what: string; onRetry?: () => void }) => (
  <div role="alert" className="flex flex-wrap items-center justify-between gap-4 px-5 py-6">
    <p className="text-danger">Couldn't load {what}. Check your connection and try again.</p>
    {onRetry && <Button onClick={onRetry}>try again</Button>}
  </div>
);

export const Skeleton = ({ className }: { className?: string }) => (
  <div aria-hidden className={cx('animate-pulse rounded bg-raised', className)} />
);

export const SkeletonRows = ({ rows = 4 }: { rows?: number }) => (
  <div role="status" aria-label="Loading" className="divide-y">
    {Array.from({ length: rows }, (_, i) => (
      <div key={i} className="px-5 py-4">
        <Skeleton className="mb-2 h-4 w-1/3" />
        <Skeleton className="h-3 w-1/2" />
      </div>
    ))}
  </div>
);
