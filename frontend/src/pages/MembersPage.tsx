import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from 'react-query';
import { invitationsAPI, membersAPI } from '../api/api';
import JoinLinkCard from '../components/common/JoinLinkCard';
import CopyField from '../components/common/CopyField';
import { Button, Card, CardHeader, ConfirmButton, ErrorState, Field, PageHeader, SkeletonRows, TextField } from '../components/ui';
import { useToast } from '../context/ToastContext';
import { useRole } from '../hooks/useRole';
import { errorMessage } from '../lib/errors';
import type { Member, MembershipRole } from '../types';

const ROLES: Record<MembershipRole, string> = {
  owner: 'can do everything, including managing people and billing',
  member: 'can see and change the inventory',
  borrower: 'can only browse, check things out and return them',
};

interface RoleSelectProps {
  id: string;
  value: MembershipRole;
  onChange: (role: MembershipRole) => void;
}

const RoleSelect = ({ id, value, onChange }: RoleSelectProps) => (
  <Field id={id} label="role" hint={`A${value === 'owner' ? 'n' : ''} ${value} ${ROLES[value]}.`}>
    <select id={id} className="input" value={value} onChange={(e) => onChange(e.target.value as MembershipRole)}>
      {(Object.keys(ROLES) as MembershipRole[]).map((role) => (
        <option key={role} value={role}>
          {role}
        </option>
      ))}
    </select>
  </Field>
);

const MemberForm = ({ member, onDone }: { member: Member; onDone: () => void }) => {
  const queryClient = useQueryClient();
  const [name, setName] = useState(member.name ?? '');
  const [role, setRole] = useState(member.role);
  const save = useMutation(() => membersAPI.update(member.user_id, { name, role }), {
    onSuccess: () => {
      queryClient.invalidateQueries('members');
      onDone();
    },
  });
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
      className="w-full space-y-4 pb-2 pt-3"
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          id={`name-${member.user_id}`}
          label="name"
          maxLength={100}
          hint="Shown when they borrow something."
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <RoleSelect id={`role-${member.user_id}`} value={role} onChange={setRole} />
      </div>
      <Button type="submit" variant="primary" disabled={save.isLoading}>
        {save.isLoading ? 'saving…' : 'save'}
      </Button>
      {save.isError && (
        <p role="alert" className="text-sm text-danger">
          {errorMessage(save.error, "Couldn't save that. Please try again.")}
        </p>
      )}
    </form>
  );
};

const MemberRow = ({ member }: { member: Member }) => {
  const { isOwner } = useRole();
  const showToast = useToast();
  const queryClient = useQueryClient();
  const [isEditing, setIsEditing] = useState(false);
  const remove = useMutation(() => membersAPI.remove(member.user_id), {
    onSuccess: () => queryClient.invalidateQueries('members'),
    onError: (err: any) => {
      showToast(errorMessage(err, "Couldn't remove them. Please try again."), { error: true });
    },
  });
  const login = member.email || member.username;

  return (
    <li className="flex min-h-[64px] flex-wrap items-center justify-between gap-x-4 gap-y-1 px-5 py-3">
      <div className="min-w-0 flex-1 basis-48">
        <p className="break-words font-medium">{member.name || login}</p>
        <p className="break-words text-sm text-muted">
          {member.role}
          {member.name && `, ${login}`}
        </p>
      </div>
      {isOwner && (
        <div className="flex gap-2">
          <Button onClick={() => setIsEditing((v) => !v)} aria-expanded={isEditing} aria-label={`Edit ${login}`}>
            {isEditing ? 'never mind' : 'edit'}
          </Button>
          <ConfirmButton confirmLabel="press again to remove" onConfirm={() => remove.mutate()}>
            remove
          </ConfirmButton>
        </div>
      )}
      {isEditing && <MemberForm member={member} onDone={() => setIsEditing(false)} />}
    </li>
  );
};

const MembersPage = () => {
  const { isOwner } = useRole();
  const { data: members, isError, refetch } = useQuery('members', membersAPI.list);

  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState<MembershipRole>('member');
  const invite = useMutation(() => invitationsAPI.create(inviteEmail, inviteRole), {
    onSuccess: () => setInviteEmail(''),
  });

  return (
    <>
      <PageHeader
        title="members"
        description="Owners and members can see and change this workspace's inventory. Borrowers can only take things and bring them back, and don't count towards your plan."
      />

      {isOwner && (
        <Card className="mb-4">
          <CardHeader title="invite someone" />
          <form
            onSubmit={(e) => {
              e.preventDefault();
              invite.mutate();
            }}
            className="space-y-4 p-5"
          >
            <div className="grid gap-4 sm:grid-cols-2">
              <TextField
                id="invite-email"
                label="their email"
                type="email"
                required
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
              />
              <RoleSelect id="invite-role" value={inviteRole} onChange={setInviteRole} />
            </div>
            <Button type="submit" variant="primary" disabled={invite.isLoading}>
              create invite link
            </Button>
            {invite.isError && (
              <p role="alert" className="text-sm text-danger">
                {errorMessage(invite.error, "Couldn't create the invitation. Please try again.")}
              </p>
            )}
            {invite.data && (
              <CopyField
                label={`Send ${invite.data.email} this link however you like. It lets them join as a${
                  invite.data.role === 'owner' ? 'n' : ''
                } ${invite.data.role}.`}
                value={invite.data.invite_url}
              />
            )}
          </form>
        </Card>
      )}

      {isOwner && <JoinLinkCard />}

      <Card>
        {isError ? (
          <ErrorState what="members" onRetry={() => refetch()} />
        ) : !members ? (
          <SkeletonRows rows={2} />
        ) : (
          <ul className="divide-y">
            {members.map((member) => (
              <MemberRow key={member.user_id} member={member} />
            ))}
          </ul>
        )}
      </Card>
    </>
  );
};

export default MembersPage;
