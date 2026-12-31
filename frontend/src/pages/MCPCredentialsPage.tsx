import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from 'react-query';
import { mcpCredentialsAPI } from '../api/api';
import ConnectedApps from '../components/common/ConnectedApps';
import CopyField from '../components/common/CopyField';
import Webhooks from '../components/common/Webhooks';
import { useRole } from '../hooks/useRole';
import { Button, Card, CardHeader, ConfirmButton, EmptyState, ErrorState, Field, PageHeader, SkeletonRows, TextField } from '../components/ui';
import { useToast } from '../context/ToastContext';
import { errorMessage } from '../lib/errors';
import { formatAgo } from '../lib/format';
import type { MCPCredentialScope } from '../types';

const MCPCredentialsPage = () => {
  const { isOwner } = useRole();

  const showToast = useToast();
  const queryClient = useQueryClient();
  const { data: credentials, isError, refetch } = useQuery('mcp-credentials', mcpCredentialsAPI.list, {
    enabled: isOwner,
  });

  const [name, setName] = useState('');
  const [scope, setScope] = useState<MCPCredentialScope>('read_write');
  const [newToken, setNewToken] = useState<string | null>(null);
  const [createError, setCreateError] = useState<string | null>(null);

  const createMutation = useMutation(
    (vars: { name: string; scope: MCPCredentialScope }) => mcpCredentialsAPI.create(vars.name, vars.scope),
    {
      onSuccess: (created) => {
        setNewToken(created.token);
        setName('');
        queryClient.invalidateQueries('mcp-credentials');
      },
      onError: (err: any) => {
        setCreateError(errorMessage(err, "Couldn't create the token. Please try again."));
      },
    }
  );

  const revokeMutation = useMutation(mcpCredentialsAPI.revoke, {
    onSuccess: () => queryClient.invalidateQueries('mcp-credentials'),
    onError: (err: any) => {
      showToast(errorMessage(err, "Couldn't revoke the token. Please try again."), { error: true });
    },
  });

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault();
    setCreateError(null);
    setNewToken(null);
    createMutation.mutate({ name, scope });
  };

  if (!isOwner) {
    return (
      <>
        <PageHeader
          title="agent access"
          description="Apps you have connected to this workspace. Only the workspace owner can create tokens."
        />
        <ConnectedApps />
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="agent access"
        description="Apps, tokens and services that can work with this workspace's inventory. Each one reaches only this workspace, and you can end its access at any time."
      />

      <ConnectedApps />

      <Card className="mt-4">
        <CardHeader title="new token" />
        <p className="px-5 pt-5 text-sm text-muted">
          For scripts and other platforms that can't sign in. A token works with the MCP server at{' '}
          <code className="break-all">{window.location.origin}/mcp</code> and the API at{' '}
          <code className="break-all">{window.location.origin}/api</code>.
        </p>
        <form onSubmit={handleCreate} className="flex flex-col gap-4 p-5 sm:flex-row sm:items-end">
          <div className="flex-1">
            <TextField
              id="token-name"
              label="name"
              required
              placeholder="Claude Desktop"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <Field id="token-scope" label="can">
            <select
              id="token-scope"
              value={scope}
              onChange={(e) => setScope(e.target.value as MCPCredentialScope)}
              className="input"
            >
              <option value="read_write">read and write</option>
              <option value="read_only">read only</option>
            </select>
          </Field>
          <Button type="submit" variant="primary" disabled={createMutation.isLoading}>
            create token
          </Button>
        </form>
        {(createError || newToken) && (
          <div className="px-5 pb-5">
            {createError && (
              <p role="alert" className="text-sm text-danger">
                {createError}
              </p>
            )}
            {newToken && <CopyField label="Copy this token now. It won't be shown again." value={newToken} />}
          </div>
        )}
      </Card>

      <Card className="mt-4">
        <CardHeader title="active tokens" />
        {isError ? (
          <ErrorState what="your tokens" onRetry={() => refetch()} />
        ) : !credentials ? (
          <SkeletonRows rows={2} />
        ) : credentials.length === 0 ? (
          <EmptyState title="No tokens yet" />
        ) : (
          <ul className="divide-y">
            {credentials.map((credential) => (
              <li key={credential.id} className="flex items-center justify-between gap-4 px-5 py-3">
                <div className="min-w-0">
                  <p className="break-words font-medium">{credential.name}</p>
                  <p className="text-sm text-muted">
                    <code>{credential.token_prefix}…</code>,{' '}
                    {credential.scope === 'read_only' ? 'read only' : 'read and write'},{' '}
                    {credential.last_used_at ? `last used ${formatAgo(credential.last_used_at)}` : 'never used'}
                  </p>
                </div>
                <ConfirmButton
                  confirmLabel="press again to revoke"
                  onConfirm={() => revokeMutation.mutate(credential.id)}
                >
                  revoke
                </ConfirmButton>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Webhooks />
    </>
  );
};

export default MCPCredentialsPage;
