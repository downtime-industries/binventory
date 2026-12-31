import { useMutation, useQuery, useQueryClient } from 'react-query';
import { connectedAppsAPI } from '../../api/api';
import { useToast } from '../../context/ToastContext';
import { errorMessage } from '../../lib/errors';
import { formatAgo } from '../../lib/format';
import { Card, CardHeader, ConfirmButton, EmptyState, ErrorState, SkeletonRows } from '../ui';

const ConnectedApps = () => {
  const showToast = useToast();
  const queryClient = useQueryClient();
  const { data: apps, isError, refetch } = useQuery('connected-apps', connectedAppsAPI.list);

  const disconnect = useMutation(connectedAppsAPI.disconnect, {
    onSuccess: () => queryClient.invalidateQueries('connected-apps'),
    onError: (err: any) => {
      showToast(errorMessage(err, "Couldn't disconnect the app. Please try again."), { error: true });
    },
  });

  return (
    <Card>
      <CardHeader title="connected apps" />
      {isError ? (
        <ErrorState what="your connected apps" onRetry={() => refetch()} />
      ) : !apps ? (
        <SkeletonRows rows={2} />
      ) : apps.length === 0 ? (
        <EmptyState title="No apps yet">
          Add <code className="break-all">{window.location.origin}/mcp</code> as a connector in Claude, ChatGPT or another
          app, and sign in when it asks.
        </EmptyState>
      ) : (
        <ul className="divide-y">
          {apps.map((app) => (
            <li key={app.id} className="flex items-center justify-between gap-4 px-5 py-3">
              <div className="min-w-0">
                <p className="break-words font-medium">{app.name}</p>
                <p className="break-words text-sm text-muted">
                  {app.can_write ? 'read and write' : 'read only'}, connected by {app.connected_by},{' '}
                  {app.last_used_at ? `last used ${formatAgo(app.last_used_at)}` : 'never used'}
                </p>
              </div>
              <ConfirmButton
                confirmLabel="press again to disconnect"
                onConfirm={() => disconnect.mutate(app.id)}
              >
                disconnect
              </ConfirmButton>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
};

export default ConnectedApps;
