import { ReactNode } from 'react';
import Logo from '../components/common/Logo';

// The logo on a dot grille: a green lid over a blue bin, with things in it.
const GRILLE = [
  '.................',
  '.................',
  '.................',
  '..ggggggggggggg..',
  '..ggggggggggggg..',
  '.................',
  '...bbbbbbbbbbb...',
  '...b.........b...',
  '...b.........b...',
  '...b.........b...',
  '...b..ggg.g..b...',
  '...bgggggggggb...',
  '...bbbbbbbbbbb...',
  '.................',
  '.................',
  '.................',
];
const DOT: Record<string, string> = { '.': 'fill-ink/10', g: 'fill-green', b: 'fill-blue' };

const AuthLayout = ({ title, description, children }: { title: string; description?: ReactNode; children: ReactNode }) => (
  <div className="grid min-h-screen lg:grid-cols-2">
    <div className="flex min-w-0 flex-col px-5 py-6 sm:px-10">
      <Logo />
      <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center py-12">
        <h1 className="break-words text-page font-light">{title}</h1>
        {description && <p className="mt-2 text-muted">{description}</p>}
        <div className="mt-8">{children}</div>
      </main>
    </div>
    <div aria-hidden className="display hidden items-center justify-center border-l p-12 lg:flex">
      <svg viewBox="0 0 170 160" className="w-full max-w-xl">
        {GRILLE.flatMap((row, y) =>
          [...row].map((dot, x) => <circle key={`${x}-${y}`} cx={5 + x * 10} cy={5 + y * 10} r="3.4" className={DOT[dot]} />)
        )}
      </svg>
    </div>
  </div>
);

export const FormError = ({ children }: { children: ReactNode }) => (
  <p role="alert" className="rounded border border-danger px-3 py-2 text-sm text-danger">
    {children}
  </p>
);

export default AuthLayout;
