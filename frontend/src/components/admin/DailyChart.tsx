import { KeyboardEvent, PointerEvent, useState } from 'react';
import { cx } from '../../lib/cx';
import { formatNumber, plural } from '../../lib/format';
import { Card, CardHeader } from '../ui';

export interface DailyPoint {
  date: string; // YYYY-MM-DD, in UTC
  value: number;
}

interface DailyChartProps {
  title: string;
  note: string;
  noun: string;
  points: DailyPoint[];
}

const formatDay = (date: string) =>
  new Date(`${date}T00:00:00Z`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', timeZone: 'UTC' });

// The smallest round, even number that fits, so that half of it is a whole number.
const axisTop = (max: number) => {
  for (let scale = 1; ; scale *= 10) {
    const step = [2, 4, 6, 10].find((n) => n * scale >= max);
    if (step) return step * scale;
  }
};

// One column a day. Neutral ink, because blue and green already mean places
// and things; the column being read lights blue.
const DailyChart = ({ title, note, noun, points }: DailyChartProps) => {
  const [active, setActive] = useState<number | null>(null);
  const top = axisTop(Math.max(...points.map((p) => p.value)));
  const last = points.length - 1;
  const read = active === null ? null : points[active];

  const handlePointer = (e: PointerEvent<HTMLDivElement>) => {
    const { left, width } = e.currentTarget.getBoundingClientRect();
    setActive(Math.min(last, Math.max(0, Math.floor(((e.clientX - left) / width) * points.length))));
  };

  const handleKey = (e: KeyboardEvent) => {
    const from = active ?? last;
    const next = { ArrowLeft: from - 1, ArrowRight: from + 1, Home: 0, End: last }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    setActive(Math.min(last, Math.max(0, next)));
  };

  return (
    <Card>
      <CardHeader title={title} />
      <div className="px-5 pb-5 pt-4">
        <p className="text-sm text-muted lg:min-h-[2.5rem]">{note}</p>
        <div className="mt-5 flex gap-2">
          <div aria-hidden className="flex h-40 flex-col justify-between text-right text-label leading-none text-muted">
            {[top, top / 2, 0].map((tick) => (
              <span key={tick} className="flex h-0 items-center justify-end">
                {formatNumber(tick)}
              </span>
            ))}
          </div>
          <div className="min-w-0 flex-1">
            <div
              tabIndex={0}
              role="group"
              aria-label={`${title}, by day. Use the arrow keys to read each day.`}
              onPointerDown={handlePointer}
              onPointerMove={handlePointer}
              onPointerLeave={(e) => e.pointerType === 'mouse' && setActive(null)}
              onFocus={(e) => e.currentTarget.matches(':focus-visible') && setActive(active ?? last)}
              onBlur={() => setActive(null)}
              onKeyDown={handleKey}
              className="relative flex h-40 touch-pan-y"
            >
              <div aria-hidden className="pointer-events-none absolute inset-0 flex flex-col justify-between">
                {[top, top / 2, 0].map((tick) => (
                  <span key={tick} className="h-px bg-line" />
                ))}
              </div>
              {points.map((point, i) => (
                <div key={point.date} aria-hidden className="relative flex flex-1 items-end justify-center px-px">
                  <span
                    className={cx('w-full max-w-[24px] rounded-t-md', i === active ? 'bg-blue-ink' : 'bg-ink')}
                    style={{ height: `${(point.value / top) * 100}%` }}
                  />
                </div>
              ))}
              {read && active !== null && (
                <div
                  className={cx(
                    'pointer-events-none absolute bottom-full z-10 mb-1 whitespace-nowrap rounded border border-control bg-surface px-3 py-1.5 text-sm',
                    active < points.length / 2 ? 'left-0' : 'right-0'
                  )}
                >
                  <span className="font-medium">{plural(read.value, noun)}</span>{' '}
                  <span className="text-muted">{formatDay(read.date)}</span>
                </div>
              )}
              <span className="sr-only" aria-live="polite">
                {read && `${formatDay(read.date)}: ${plural(read.value, noun)}`}
              </span>
            </div>
            <div aria-hidden className="mt-2 flex justify-between text-label text-muted">
              {[0, Math.floor(points.length / 2), last].map((i) => (
                <span key={i}>{formatDay(points[i].date)}</span>
              ))}
            </div>
          </div>
        </div>
        <details className="mt-4 text-sm">
          <summary className="inline-block cursor-pointer py-1 text-muted hover:text-ink">show as a table</summary>
          <div className="mt-2 max-h-60 overflow-y-auto border-y">
            <table className="w-full">
              <thead className="sr-only">
                <tr>
                  <th>day</th>
                  <th>{title}</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {[...points].reverse().map((point) => (
                  <tr key={point.date}>
                    <td className="py-1.5 text-muted">{formatDay(point.date)}</td>
                    <td className="py-1.5 text-right">{formatNumber(point.value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </div>
    </Card>
  );
};

export default DailyChart;
