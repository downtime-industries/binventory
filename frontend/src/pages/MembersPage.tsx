import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from 'react-query';
import { invitationsAPI, membersAPI } from '../api/api';
import { useWorkspace } from '../context/WorkspaceContext';

const MembersPage = () => {
  const { memberships, workspaceId } = useWorkspace();
  const currentMembership = memberships.find((m) => m.workspace.id === workspaceId);
  const isOwner = currentMembership?.role === 'owner';

  const queryClient = useQueryClient();
  const { data: members = [], isLoading } = useQuery('members', membersAPI.list);

  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteLink, setInviteLink] = useState<string | null>(null);
  const [inviteError, setInviteError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const removeMutation = useMutation(membersAPI.remove, {
    onSuccess: () => queryClient.invalidateQueries('members'),
    onError: (err: any) => {
      alert(err?.response?.data?.detail || 'Failed to remove member.');
    },
  });

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    setInviteError(null);
    setInviteLink(null);
    try {
      const invite = await invitationsAPI.create(inviteEmail);
      setInviteLink(invite.invite_url);
      setInviteEmail('');
    } catch (err: any) {
      setInviteError(err?.response?.data?.detail || 'Failed to create invitation.');
    }
  };

  const handleCopy = () => {
    if (!inviteLink) return;
    navigator.clipboard.writeText(inviteLink);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleRemove = (userId: number) => {
    if (window.confirm('Remove this member from the workspace?')) {
      removeMutation.mutate(userId);
    }
  };

  return (
    <div>
      <h1 className="text-2xl font-bold mb-6">Workspace Members</h1>

      {isOwner && (
        <div className="mb-8 bg-white dark:bg-gray-800 rounded-lg shadow p-4">
          <h2 className="text-lg font-medium mb-3">Invite someone</h2>
          <form onSubmit={handleInvite} className="flex flex-col sm:flex-row gap-2">
            <input
              type="email"
              required
              placeholder="email@example.com"
              value={inviteEmail}
              onChange={(e) => setInviteEmail(e.target.value)}
              className="flex-grow rounded-md border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-gray-700 dark:border-gray-600 dark:text-white"
            />
            <button type="submit" className="btn btn-primary whitespace-nowrap">
              Create Invite Link
            </button>
          </form>
          {inviteError && (
            <p className="mt-2 text-sm text-red-600 dark:text-red-400">{inviteError}</p>
          )}
          {inviteLink && (
            <div className="mt-3 flex items-center gap-2 p-2 bg-gray-50 dark:bg-gray-700 rounded">
              <code className="flex-grow text-sm truncate">{inviteLink}</code>
              <button
                onClick={handleCopy}
                className="text-sm text-blue-600 dark:text-blue-400 hover:underline whitespace-nowrap"
              >
                {copied ? 'Copied!' : 'Copy'}
              </button>
            </div>
          )}
          <p className="mt-2 text-xs text-gray-500 dark:text-gray-400">
            Share this link however you like (text, email, chat) - it lets the invited person join.
          </p>
        </div>
      )}

      <div className="bg-white dark:bg-gray-800 rounded-lg shadow divide-y dark:divide-gray-700">
        {isLoading ? (
          <p className="p-4 text-gray-500 dark:text-gray-400">Loading...</p>
        ) : (
          members.map((member) => (
            <div key={member.user_id} className="flex justify-between items-center p-4">
              <div>
                <p className="font-medium text-gray-900 dark:text-white">
                  {member.email || member.username}
                </p>
                <p className="text-sm text-gray-500 dark:text-gray-400 capitalize">{member.role}</p>
              </div>
              {isOwner && (
                <button
                  onClick={() => handleRemove(member.user_id)}
                  className="text-sm text-red-600 dark:text-red-400 hover:underline"
                >
                  Remove
                </button>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
};

export default MembersPage;
