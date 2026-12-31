import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from 'react-query';
import { invitationsAPI, membersAPI } from '../api/api';
import CopyField from '../components/common/CopyField';
import { Button, Card, CardHeader, ConfirmButton, ErrorState, PageHeader, SkeletonRows, TextField } from '../components/ui';
import { useToast } from '../context/ToastContext';
import { useWorkspace } from '../context/WorkspaceContext';
import { errorMessage } from '../lib/errors';

const MembersPage = () => {
  const { memberships, workspaceId } = useWorkspace();
  const currentMembership = memberships.find((m) => m.workspace.id === workspaceId);
  const isOwner = currentMembership?.role === 'owner';

  const showToast = useToast();
  const queryClient = useQueryClient();
  const { data: members, isError, refetch } = useQuery('members', membersAPI.list);

  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteLink, setInviteLink] = useState<string | null>(null);
  const [inviteError, setInviteError] = useState<string | null>(null);

  const removeMutation = useMutation(membersAPI.remove, {
    onSuccess: () => queryClient.invalidateQueries('members'),
    onError: (err: any) => {
      showToast(errorMessage(err, "Couldn't remove them. Please try again."), { error: true });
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
      setInviteError(errorMessage(err, "Couldn't create the invitation. Please try again."));
    }
  };

  return (
    <>
      <PageHeader title="members" description="Everyone here can see and change this workspace's inventory." />

      {isOwner && (
        <Card className="mb-4">
          <CardHeader title="invite someone" />
          <form onSubmit={handleInvite} className="flex flex-col gap-4 p-5 sm:flex-row sm:items-end">
            <div className="flex-1">
              <TextField
                id="invite-email"
                label="their email"
                type="email"
                required
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
              />
            </div>
            <Button type="submit" variant="primary">
              create invite link
            </Button>
          </form>
          {(inviteError || inviteLink) && (
            <div className="px-5 pb-5">
              {inviteError && (
                <p role="alert" className="text-sm text-danger">
                  {inviteError}
                </p>
              )}
              {inviteLink && <CopyField label="Send them this link however you like. It lets them join." value={inviteLink} />}
            </div>
          )}
        </Card>
      )}

      <Card>
        {isError ? (
          <ErrorState what="members" onRetry={() => refetch()} />
        ) : !members ? (
          <SkeletonRows rows={2} />
        ) : (
          <ul className="divide-y">
            {members.map((member) => (
              <li key={member.user_id} className="flex min-h-[64px] items-center justify-between gap-4 px-5 py-3">
                <div className="min-w-0">
                  <p className="break-words font-medium">{member.email || member.username}</p>
                  <p className="text-sm text-muted">{member.role}</p>
                </div>
                {isOwner && (
                  <ConfirmButton
                    confirmLabel="press again to remove"
                    onConfirm={() => removeMutation.mutate(member.user_id)}
                  >
                    remove
                  </ConfirmButton>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
};

export default MembersPage;
