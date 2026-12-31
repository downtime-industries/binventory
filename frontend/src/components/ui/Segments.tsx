import { cx } from '../../lib/cx';

// Which of the seven segments each digit lights, clockwise from the top with
// the middle bar last.
const LIT = ['abcdef', 'bc', 'abdeg', 'abcdg', 'bcfg', 'acdfg', 'acdefg', 'abc', 'abcdefg', 'abcdfg'];

const across = (y: number) => `M2.8 ${y}l1.6-1.6h13.2l1.6 1.6-1.6 1.6H4.4z`;
const down = (x: number, y: number) => `M${x} ${y}l1.6 1.6v13.2l-1.6 1.6-1.6-1.6V${y + 1.6}z`;

const SEGMENTS: Record<string, string> = {
  a: across(2),
  b: down(20, 2.8),
  c: down(20, 20.8),
  d: across(38),
  e: down(2, 20.8),
  f: down(2, 2.8),
  g: across(20),
};
const ALL = Object.values(SEGMENTS).join('');

const ADVANCE = 29;

interface SegmentsProps {
  value: string | undefined; // already formatted; undefined while loading
  digits?: number; // positions on the display, unlit ones included
  className?: string;
}

// A figure on a segment display. Unused positions and segments stay faintly
// visible, the way they do on real glass.
const Segments = ({ value, digits = 4, className }: SegmentsProps) => {
  const unit = value?.match(/^\D+/)?.[0];
  const cells: { digit?: number; mark?: string }[] = [];
  for (const char of value ?? '') {
    if (/\d/.test(char)) cells.push({ digit: Number(char) });
    else if (cells.length > 0) cells[cells.length - 1].mark = char;
  }
  while (cells.length < digits) cells.unshift({});

  return (
    <span className="flex min-w-0 items-start gap-1.5">
      <span className="sr-only">{value ?? 'loading'}</span>
      {unit && (
        <span aria-hidden className="text-sm leading-none">
          {unit}
        </span>
      )}
      <svg
        viewBox={`0 0 ${cells.length * ADVANCE - 3} 44`}
        preserveAspectRatio="xMinYMid meet"
        className={cx('min-w-0 max-w-full', className)}
        aria-hidden
      >
        {cells.map(({ digit, mark }, i) => (
          <g key={i} transform={`translate(${i * ADVANCE})`}>
            <path d={ALL} className="fill-ink/10" />
            {digit !== undefined && <path d={[...LIT[digit]].map((s) => SEGMENTS[s]).join('')} fill="currentColor" />}
            {mark && <path d={mark === ',' ? 'M24 36.4h3.2L25 43h-2z' : 'M23.6 36.4h3.2v3.2h-3.2z'} fill="currentColor" />}
          </g>
        ))}
      </svg>
    </span>
  );
};

export default Segments;
