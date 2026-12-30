import { ButtonHTMLAttributes, ComponentType, SVGProps, useEffect, useState } from 'react';
import { Link, LinkProps } from 'react-router-dom';
import { cx } from '../../lib/cx';

type Variant = 'primary' | 'outline' | 'ghost' | 'danger';
type Icon = ComponentType<SVGProps<SVGSVGElement>>;

const VARIANT: Record<Variant, string> = {
  primary: 'cap border-green bg-green text-black [--side:var(--green-side)] hover:brightness-110',
  outline: 'cap border-control bg-surface text-ink hover:border-blue-ink hover:text-blue-ink hover:[--side:var(--blue-ink)]',
  ghost: 'border-transparent text-muted hover:bg-raised hover:text-ink',
  danger: 'cap border-danger bg-surface text-danger [--side:var(--danger)] hover:bg-danger hover:text-bg',
};

const buttonClass = (variant: Variant, className?: string) =>
  cx(
    'inline-flex min-h-[40px] items-center justify-center gap-2 whitespace-nowrap rounded border px-4 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50',
    VARIANT[variant],
    className
  );

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  icon?: Icon;
}

export const Button = ({ variant = 'outline', icon: IconEl, className, children, type = 'button', ...rest }: ButtonProps) => (
  <button type={type} className={buttonClass(variant, className)} {...rest}>
    {IconEl && <IconEl className="h-4 w-4 flex-none" aria-hidden />}
    {children}
  </button>
);

interface ButtonLinkProps extends LinkProps {
  variant?: Variant;
  icon?: Icon;
}

export const ButtonLink = ({ variant = 'outline', icon: IconEl, className, children, ...rest }: ButtonLinkProps) => (
  <Link className={buttonClass(variant, className as string)} {...rest}>
    {IconEl && <IconEl className="h-4 w-4 flex-none" aria-hidden />}
    {children}
  </Link>
);

interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  label: string;
  icon: Icon;
}

export const IconButton = ({ label, icon: IconEl, className, ...rest }: IconButtonProps) => (
  <button
    type="button"
    aria-label={label}
    title={label}
    className={cx(
      'inline-flex h-10 w-10 flex-none items-center justify-center rounded text-muted transition-colors hover:bg-raised hover:text-ink disabled:opacity-50',
      className
    )}
    {...rest}
  >
    <IconEl className="h-5 w-5" aria-hidden />
  </button>
);

interface ConfirmButtonProps extends Omit<ButtonProps, 'onClick'> {
  confirmLabel: string;
  onConfirm: () => void;
}

// Destructive actions take two presses on the same button instead of a
// browser confirm() dialog. It disarms itself if the second never comes.
export const ConfirmButton = ({ confirmLabel, onConfirm, children, ...rest }: ConfirmButtonProps) => {
  const [armed, setArmed] = useState(false);

  useEffect(() => {
    if (!armed) return;
    const timeout = setTimeout(() => setArmed(false), 4000);
    return () => clearTimeout(timeout);
  }, [armed]);

  return (
    <Button
      {...rest}
      variant={armed ? 'danger' : rest.variant ?? 'ghost'}
      onBlur={() => setArmed(false)}
      onClick={() => {
        if (armed) onConfirm();
        setArmed(!armed);
      }}
    >
      <span aria-live="polite">{armed ? confirmLabel : children}</span>
    </Button>
  );
};
