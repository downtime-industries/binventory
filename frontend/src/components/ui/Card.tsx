import { HTMLAttributes, ReactNode } from 'react';
import { cx } from '../../lib/cx';

type Tone = 'neutral' | 'blue' | 'green';

const TONE: Record<Tone, string> = {
  neutral: 'border-line',
  blue: 'border-blue',
  green: 'border-green',
};

interface CardProps extends HTMLAttributes<HTMLElement> {
  // The outline says what the card holds: blue for places, green for things.
  tone?: Tone;
}

export const Card = ({ tone = 'neutral', className, ...rest }: CardProps) => (
  <section data-tone={tone} className={cx('min-w-0 rounded-lg border bg-surface', TONE[tone], className)} {...rest} />
);

export const CardHeader = ({ title, action }: { title: ReactNode; action?: ReactNode }) => (
  <div className="flex min-h-[40px] items-stretch justify-between gap-4 border-b">
    <h2 className="tab flex items-center rounded-tl-md px-5 font-medium">{title}</h2>
    {action && <div className="flex items-center py-1 pr-5">{action}</div>}
  </div>
);
