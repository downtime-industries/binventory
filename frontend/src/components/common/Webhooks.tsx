import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from 'react-query';
import { webhooksAPI } from '../../api/api';
import { useToast } from '../../context/ToastContext';
import { errorMessage } from '../../lib/errors';
import { formatAgo } from '../../lib/format';
import type { Webhook, WebhookEvent } from '../../types';
import { Button, Card, CardHeader, ConfirmButton, ErrorState, SkeletonRows, TextField } from '../ui';
import CopyField from './CopyField';

const EVENTS: Record<WebhookEvent, string> = {
  'item.checked_out': 'checked out',
  'item.returned': 'returned',
  'item.overdue': 'overdue',
  'item.created': 'added',
  'item.updated': 'changed',
  'item.deleted': 'deleted',
};
const ALL = Object.keys(EVENTS) as WebhookEvent[];

const WebhookRow = ({ webhook }: { webhook: Webhook }) => {
  const showToast = useToast();
  const queryClient = useQueryClient();
  const refresh = () => queryClient.invalidateQueries('webhooks');

  const test = useMutation(() => webhooksAPI.test(webhook.id), {
    onSuccess: ({ ok, error }) => {
      refresh();
      showToast(ok ? 'The test message arrived' : `The test failed: ${error}`, { error: !ok });
    },
    onError: (err: any) => showToast(errorMessage(err, "Couldn't send a test. Please try again."), { error: true }),
  });
  const remove = useMutation(() => webhooksAPI.remove(webhook.id), {
    onSuccess: refresh,
    onError: (err: any) => showToast(errorMessage(err, "Couldn't remove it. Please try again."), { error: true }),
  });

  return (
    <li className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-3">
      <div className="min-w-0 flex-1 basis-64">
        <p className="break-all font-medium">{webhook.url}</p>
        <p className="text-sm text-muted">
          when items are {webhook.events.map((event) => EVENTS[event] ?? event).join(', ')}
        </p>
        {webhook.last_error ? (
          <p className="text-sm text-danger">
            {webhook.last_error}
            {webhook.last_error_at && `, ${formatAgo(webhook.last_error_at)}`}
          </p>
        ) : (
          <p className="text-sm text-muted">
            {webhook.last_success_at ? `last sent ${formatAgo(webhook.last_success_at)}` : 'nothing sent yet'}
          </p>
        )}
      </div>
      <div className="flex gap-2">
        <Button onClick={() => test.mutate()} disabled={test.isLoading}>
          {test.isLoading ? 'sending…' : 'send a test'}
        </Button>
        <ConfirmButton confirmLabel="press again to remove" onConfirm={() => remove.mutate()}>
          remove
        </ConfirmButton>
      </div>
    </li>
  );
};

// Tells other services when something changes. Owners only.
const Webhooks = () => {
  const queryClient = useQueryClient();
  const { data: webhooks, isError, refetch } = useQuery('webhooks', webhooksAPI.list);
  const [url, setUrl] = useState('');
  const [events, setEvents] = useState<WebhookEvent[]>(['item.checked_out', 'item.returned', 'item.overdue']);
  const create = useMutation(() => webhooksAPI.create(url, events), {
    onSuccess: () => {
      setUrl('');
      queryClient.invalidateQueries('webhooks');
    },
  });

  return (
    <Card className="mt-4">
      <CardHeader title="webhooks" />
      <p className="max-w-prose px-5 pt-5 text-sm text-muted">
        Sends a message to an address of yours when something happens here, so tools like Zapier, Make or n8n can act on
        it.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate();
        }}
        className="space-y-4 p-5"
      >
        <TextField
          id="webhook-url"
          label="address"
          type="url"
          required
          placeholder="https://"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />
        <fieldset>
          <legend className="text-label text-muted">send when an item is</legend>
          <div className="mt-2 flex flex-wrap gap-x-6 gap-y-2">
            {ALL.map((event) => (
              <label key={event} className="flex min-h-[32px] items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-green"
                  checked={events.includes(event)}
                  onChange={(e) =>
                    setEvents(e.target.checked ? [...events, event] : events.filter((other) => other !== event))
                  }
                />
                {EVENTS[event]}
              </label>
            ))}
          </div>
        </fieldset>
        <Button type="submit" variant="primary" disabled={create.isLoading || events.length === 0}>
          add webhook
        </Button>
        {create.isError && (
          <p role="alert" className="text-sm text-danger">
            {errorMessage(create.error, "Couldn't add the webhook. Please try again.")}
          </p>
        )}
        {create.data && (
          <CopyField
            label="Copy this signing secret now. It won't be shown again. Your service uses it to check that a message came from here."
            value={create.data.secret}
          />
        )}
      </form>
      {isError ? (
        <ErrorState what="your webhooks" onRetry={() => refetch()} />
      ) : !webhooks ? (
        <SkeletonRows rows={1} />
      ) : (
        webhooks.length > 0 && (
          <ul className="divide-y border-t">
            {webhooks.map((webhook) => (
              <WebhookRow key={webhook.id} webhook={webhook} />
            ))}
          </ul>
        )
      )}
    </Card>
  );
};

export default Webhooks;
