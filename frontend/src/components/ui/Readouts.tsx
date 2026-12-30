import { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { cx } from '../../lib/cx';
import Segments from './Segments';

export interface Readout {
  label: string;
  value: string | undefined; // undefined while loading
  hint?: string;
  to?: string;
  lit?: boolean; // green: the figure is about things that need attention
}

interface ReadoutsProps {
  readouts: Readout[];
  tone?: 'neutral' | 'blue' | 'green';
  size?: 'sm' | 'lg';
  children?: ReactNode; // a line along the bottom of the display
}

const COLUMNS = ['', 'grid-cols-1', 'grid-cols-2', 'grid-cols-3', 'grid-cols-2 xl:grid-cols-4'];

// All the figures for a page on one display, rather than a row of stat cards.
const Readouts = ({ readouts, tone = 'neutral', size = 'lg', children }: ReadoutsProps) => (
  <div
    className={cx(
      'display overflow-hidden rounded-lg border',
      tone === 'blue' && 'border-blue',
      tone === 'green' && 'border-green'
    )}
  >
    <dl className={cx('grid', COLUMNS[readouts.length])}>
      {readouts.map(({ label, value, hint, to, lit }) => (
        <div
          key={label}
          className={cx('relative flex min-w-0 flex-col p-4', size === 'lg' && 'sm:p-6', to && 'group')}
        >
          <dt className="text-label">
            {to ? (
              // Stretched over the cell so the whole readout is the target.
              <Link to={to} className="after:absolute after:inset-0 group-hover:text-blue-ink">
                {label}
              </Link>
            ) : (
              label
            )}
          </dt>
          <dd className={cx('mt-3', lit && 'text-green')}>
            <Segments value={value} className={size === 'lg' ? 'h-9 sm:h-12 lg:h-16' : 'h-8'} />
          </dd>
          {hint && <dd className="mt-3 text-label text-muted">{hint}</dd>}
        </div>
      ))}
    </dl>
    {children}
  </div>
);

export default Readouts;
