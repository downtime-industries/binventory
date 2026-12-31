import { useState } from 'react';
import { Button } from '../ui';

// A generated secret or link to hand off somewhere else.
const CopyField = ({ label, value }: { label: string; value: string }) => {
  const [status, setStatus] = useState<'idle' | 'copied' | 'failed'>('idle');

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setStatus('copied');
    } catch {
      // The clipboard API is missing on plain-http origins, which is how a
      // self-hosted install is often reached.
      setStatus('failed');
    }
    setTimeout(() => setStatus('idle'), 3000);
  };

  return (
    <div className="rounded-md border border-green p-4">
      <p className="text-sm">{label}</p>
      <div className="mt-3 flex items-center gap-3">
        <code className="min-w-0 flex-1 select-all whitespace-pre-line break-all text-sm">{value}</code>
        <Button onClick={handleCopy}>
          <span aria-live="polite">
            {status === 'copied' ? 'copied' : status === 'failed' ? 'select and copy it' : 'copy'}
          </span>
        </Button>
      </div>
    </div>
  );
};

export default CopyField;
