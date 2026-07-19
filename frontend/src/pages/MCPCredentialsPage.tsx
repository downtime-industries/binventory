import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from 'react-query';
import { mcpCredentialsAPI } from '../api/api';
import { useWorkspace } from '../context/WorkspaceContext';
import type { MCPCredentialScope } from '../types';

const MCPCredentialsPage = () => {
  const { memberships, workspaceId } = useWorkspace();
  const currentMembership = memberships.find((m) => m.workspace.id === workspaceId);
  const isOwner = currentMembership?.role === 'owner';

  const queryClient = useQueryClient();
  const { data: credentials = [], isLoading } = useQuery('mcp-credentials', mcpCredentialsAPI.list, {
    enabled: isOwner,
  });

  const [name, setName] = useState('');
  const [scope, setScope] = useState<MCPCredentialScope>('read_write');
  const [newToken, setNewToken] = useState<string | null>(null);
  const [createError, setCreateError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const createMutation = useMutation(
    (vars: { name: string; scope: MCPCredentialScope }) => mcpCredentialsAPI.create(vars.name, vars.scope),
    {
      onSuccess: (created) => {
        setNewToken(created.token);
        setName('');
        queryClient.invalidateQueries('mcp-credentials');
      },
      onError: (err: any) => {
        setCreateError(err?.response?.data?.detail || 'Failed to create credential.');
      },
    }
  );

  const revokeMutation = useMutation(mcpCredentialsAPI.revoke, {
    onSuccess: () => queryClient.invalidateQueries('mcp-credentials'),
    onError: (err: any) => {
      alert(err?.response?.data?.detail || 'Failed to revoke credential.');
    },
  });

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault();
    setCreateError(null);
    setNewToken(null);
    createMutation.mutate({ name, scope });
  };

  const handleCopy = () => {
    if (!newToken) return;
    navigator.clipboard.writeText(newToken);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleRevoke = (id: number) => {
    if (window.confirm('Revoke this MCP credential? Anything using it will stop working immediately.')) {
      revokeMutation.mutate(id);
    }
  };

  if (!isOwner) {
    return (
      <div>
        <h1 className="text-2xl font-bold mb-6">MCP Access</h1>
        <p className="text-gray-500 dark:text-gray-400">
          Only the workspace owner can manage MCP credentials.
        </p>
      </div>
    );
  }

  return (
    <div>
      <h1 className="text-2xl font-bold mb-2">MCP Access</h1>
      <p className="text-gray-500 dark:text-gray-400 mb-6">
        Bearer tokens for connecting an agent harness (Claude Desktop, a custom
        MCP client, ...) to this workspace's inventory. Each token is scoped to
        this workspace only, and can be revoked at any time.
      </p>

      <div className="mb-8 bg-white dark:bg-gray-800 rounded-lg shadow p-4">
        <h2 className="text-lg font-medium mb-3">Create a credential</h2>
        <form onSubmit={handleCreate} className="flex flex-col sm:flex-row gap-2">
          <input
            type="text"
            required
            placeholder="e.g. Claude Desktop"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="flex-grow rounded-md border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-gray-700 dark:border-gray-600 dark:text-white"
          />
          <select
            value={scope}
            onChange={(e) => setScope(e.target.value as MCPCredentialScope)}
            className="rounded-md border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-gray-700 dark:border-gray-600 dark:text-white"
          >
            <option value="read_write">Read/write</option>
            <option value="read_only">Read-only</option>
          </select>
          <button type="submit" className="btn btn-primary whitespace-nowrap">
            Create Credential
          </button>
        </form>
        {createError && <p className="mt-2 text-sm text-red-600 dark:text-red-400">{createError}</p>}
        {newToken && (
          <div className="mt-3 p-3 bg-gray-50 dark:bg-gray-700 rounded">
            <p className="text-sm font-medium text-gray-900 dark:text-white mb-1">
              Copy this token now - it won't be shown again.
            </p>
            <div className="flex items-center gap-2">
              <code className="flex-grow text-sm truncate">{newToken}</code>
              <button
                onClick={handleCopy}
                className="text-sm text-blue-600 dark:text-blue-400 hover:underline whitespace-nowrap"
              >
                {copied ? 'Copied!' : 'Copy'}
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="bg-white dark:bg-gray-800 rounded-lg shadow divide-y dark:divide-gray-700">
        {isLoading ? (
          <p className="p-4 text-gray-500 dark:text-gray-400">Loading...</p>
        ) : credentials.length === 0 ? (
          <p className="p-4 text-gray-500 dark:text-gray-400">No MCP credentials yet.</p>
        ) : (
          credentials.map((credential) => (
            <div key={credential.id} className="flex justify-between items-center p-4">
              <div>
                <p className="font-medium text-gray-900 dark:text-white">{credential.name}</p>
                <p className="text-sm text-gray-500 dark:text-gray-400">
                  <code>{credential.token_prefix}...</code> &middot;{' '}
                  {credential.scope === 'read_only' ? 'Read-only' : 'Read/write'}
                  {credential.last_used_at
                    ? ` · last used ${new Date(credential.last_used_at).toLocaleString()}`
                    : ' · never used'}
                </p>
              </div>
              <button
                onClick={() => handleRevoke(credential.id)}
                className="text-sm text-red-600 dark:text-red-400 hover:underline"
              >
                Revoke
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
};

export default MCPCredentialsPage;
