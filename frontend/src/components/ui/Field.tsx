import { InputHTMLAttributes, ReactNode } from 'react';

interface FieldProps {
  id: string;
  label: string;
  hint?: ReactNode;
  error?: string;
  children: ReactNode;
}

export const Field = ({ id, label, hint, error, children }: FieldProps) => (
  <div className="min-w-0">
    <label htmlFor={id} className="mb-1.5 block text-label text-muted">
      {label}
    </label>
    {children}
    {error ? (
      <p id={`${id}-note`} className="mt-1.5 text-label text-danger">
        {error}
      </p>
    ) : hint ? (
      <p id={`${id}-note`} className="mt-1.5 text-label text-muted">
        {hint}
      </p>
    ) : null}
  </div>
);

interface TextFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  id: string;
  label: string;
  hint?: ReactNode;
  error?: string;
}

export const TextField = ({ id, label, hint, error, ...rest }: TextFieldProps) => (
  <Field id={id} label={label} hint={hint} error={error}>
    <input
      id={id}
      className="input"
      aria-invalid={error ? true : undefined}
      aria-describedby={error || hint ? `${id}-note` : undefined}
      {...rest}
    />
  </Field>
);
