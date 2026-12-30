import { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { formatNumber, plural } from '../../lib/format';
import { locationPath } from '../../lib/links';
import type { LocationSummary } from '../../types';

const COLUMNS = 8;
const DOTS = COLUMNS * 3;

// How many items one dot stands for, so the fullest place on a board still
// fits its grille: 1, 2, 5, 10, 20, 50...
export const itemsPerDot = (locations: LocationSummary[]) => {
  const max = Math.max(0, ...locations.map((l) => l.item_count));
  for (let power = 1; ; power *= 10) {
    const step = [1, 2, 5].find((s) => s * power * DOTS >= max);
    if (step) return step * power;
  }
};

const Grille = ({ lit }: { lit: number }) => (
  <svg viewBox={`0 0 ${COLUMNS * 10 - 3} 27`} className="w-full" aria-hidden>
    {Array.from({ length: DOTS }, (_, i) => (
      <circle
        key={i}
        cx={3.5 + (i % COLUMNS) * 10}
        cy={3.5 + Math.floor(i / COLUMNS) * 10}
        r="3"
        className={i < lit ? 'fill-green-ink' : 'fill-ink/10'}
      />
    ))}
  </svg>
);

interface StorageKeyProps {
  location: LocationSummary;
  perDot: number; // from itemsPerDot, shared by every key on the board
}

const StorageKey = ({ location, perDot }: StorageKeyProps) => (
  <Link
    to={locationPath(location)}
    title={`${location.name}: ${plural(location.item_count, 'item')}, ${plural(location.total_quantity, 'unit')}`}
    className="cap flex min-h-[132px] min-w-0 flex-col rounded border border-blue bg-bg p-2.5 [--side:var(--blue)] [--travel:3px] hover:border-blue-ink hover:[--side:var(--blue-ink)]"
  >
    <span className="mb-2 line-clamp-2 break-words text-sm leading-[1.125rem]">{location.name}</span>
    <span className="mt-auto">
      <Grille lit={Math.ceil(location.item_count / perDot)} />
      <span className="mt-2 block text-figure font-light">
        {formatNumber(location.item_count)}
        <span className="sr-only"> items</span>
      </span>
    </span>
  </Link>
);

export const KeyGrid = ({ children }: { children: ReactNode }) => (
  <div className="grid grid-cols-[repeat(auto-fill,minmax(100px,1fr))] gap-x-2 gap-y-3 pb-[3px]">{children}</div>
);

export const DotScale = ({ perDot }: { perDot: number }) => (
  <p className="flex items-center gap-2 text-label text-muted">
    <span className="h-2 w-2 rounded-full bg-green-ink" aria-hidden />
    <span className="sr-only">One dot</span>
    <span>= {plural(perDot, 'item')}</span>
  </p>
);

export default StorageKey;
