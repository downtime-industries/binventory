import { useState } from 'react';
import { useAutofill, useAutofillStatus } from '../../hooks/useAutofill';
import { errorMessage } from '../../lib/errors';
import { MARKETING_URL } from '../../lib/marketing';
import { Button, TextField } from '../ui';
import type { AutofillResult } from '../../types';

// Paste a product link and the rest of the form fills itself in. Renders
// nothing on a server where autofill isn't set up.
const AutofillBox = ({ onFill }: { onFill: (result: AutofillResult) => void }) => {
  const [url, setUrl] = useState('');
  const { data: status } = useAutofillStatus();
  const { mutate, isLoading, isSuccess, error } = useAutofill();

  if (!status?.enabled) return null;

  const left = status.limit === null ? null : Math.max(status.limit - status.used, 0);

  const fill = () => {
    if (url.trim() && !isLoading && left !== 0) mutate(url.trim(), { onSuccess: onFill });
  };

  return (
    <div className="border-b p-5">
      <div className="flex items-end gap-2">
        <div className="flex-1">
          <TextField
            id="item-autofill"
            label="fill in from a product link"
            type="url"
            inputMode="url"
            placeholder="https://"
            autoComplete="off"
            value={url}
            disabled={isLoading || left === 0}
            onChange={(e) => setUrl(e.target.value)}
            onKeyDown={(e) => {
              // Enter would otherwise save the half-empty item.
              if (e.key === 'Enter') {
                e.preventDefault();
                fill();
              }
            }}
          />
        </div>
        <Button onClick={fill} disabled={isLoading || !url.trim() || left === 0}>
          {isLoading ? 'reading…' : 'fill in'}
        </Button>
      </div>
      <p role="status" className="mt-2 text-label text-muted">
        {isLoading
          ? 'Reading the page. This can take up to a minute.'
          : left === 0
            ? 'No autofills left this month. They reset on the 1st.'
            : isSuccess
              ? 'Filled in. Check the details before you save.'
              : left !== null && `${left} of ${status.limit} left this month`}
        {left === 0 && MARKETING_URL && (
          <>
            {' '}
            <a href="/billing" className="link">
              See plans
            </a>
          </>
        )}
      </p>
      {error && !isLoading && (
        <p role="alert" className="mt-2 text-label text-danger">
          {errorMessage(error, "Couldn't read that link. Please try again.")}
        </p>
      )}
    </div>
  );
};

export default AutofillBox;
