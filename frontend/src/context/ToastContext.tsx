import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from 'react';
import { cx } from '../lib/cx';

interface Toast {
  message: string;
  isError: boolean;
}

type ShowToast = (message: string, options?: { error?: boolean }) => void;

const ToastContext = createContext<ShowToast | undefined>(undefined);

export const ToastProvider = ({ children }: { children: ReactNode }) => {
  const [toast, setToast] = useState<Toast | null>(null);

  const show = useCallback<ShowToast>((message, options) => setToast({ message, isError: !!options?.error }), []);

  useEffect(() => {
    if (!toast) return;
    const timeout = setTimeout(() => setToast(null), toast.isError ? 7000 : 3500);
    return () => clearTimeout(timeout);
  }, [toast]);

  return (
    <ToastContext.Provider value={show}>
      {children}
      <div
        role="status"
        className="pointer-events-none fixed inset-x-4 bottom-24 z-[70] flex justify-center md:bottom-6"
      >
        {toast && (
          <p
            className={cx(
              'max-w-md rounded-md border bg-surface px-4 py-3 text-sm',
              toast.isError ? 'border-danger text-danger' : 'border-green'
            )}
          >
            {toast.message}
          </p>
        )}
      </div>
    </ToastContext.Provider>
  );
};

export const useToast = (): ShowToast => {
  const context = useContext(ToastContext);
  if (context === undefined) {
    throw new Error('useToast must be used within a ToastProvider');
  }
  return context;
};
