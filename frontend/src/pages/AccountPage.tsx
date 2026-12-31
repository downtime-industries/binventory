import { useState } from 'react';
import { useQuery } from 'react-query';
import { authAPI } from '../api/api';
import PasswordCard from '../components/account/PasswordCard';
import TwoFactorCard from '../components/account/TwoFactorCard';
import { Button, ButtonLink, Card, CardHeader, ErrorState, PageHeader, SkeletonRows, TextField } from '../components/ui';
import { useMe } from '../hooks/useMe';
import { FormError } from '../layouts/AuthLayout';
import { errorMessage } from '../lib/errors';
import type { AccountDeletionPreview } from '../types';

const Consequences = ({ preview }: { preview: AccountDeletionPreview }) => (
  <ul className="list-disc space-y-1.5 pl-5">
    {preview.deleted.map(({ name, item_count, paid_plan }, i) => (
      <li key={i} className="break-words">
        <strong className="font-medium">{name}</strong> is deleted, with its {item_count}{' '}
        {item_count === 1 ? 'item' : 'items'}, places, photos and connected agents.
        {paid_plan && ` Its ${paid_plan} plan is cancelled today, without a refund for time already paid for.`}
      </li>
    ))}
    {preview.left.map((name, i) => (
      <li key={i} className="break-words">
        You leave <strong className="font-medium">{name}</strong>. Its inventory stays, because other people use it.
      </li>
    ))}
    <li>Your sign-in stops working everywhere.</li>
  </ul>
);

const DeleteForm = ({ preview, onCancel }: { preview: AccountDeletionPreview; onCancel: () => void }) => {
  const { data: me } = useMe();
  const [confirmation, setConfirmation] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  if (!me) return <SkeletonRows rows={1} />;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setIsDeleting(true);
    try {
      await authAPI.deleteAccount(me.has_password ? { password: confirmation } : { username: confirmation });
      // A full load, so nothing of the account stays in memory.
      window.location.replace('/login?deleted');
    } catch (err: any) {
      setError(errorMessage(err, "Couldn't delete your account. Please try again."));
      setIsDeleting(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-5 p-5">
      <Consequences preview={preview} />
      <p className="font-medium">This can't be undone.</p>
      {error && <FormError>{error}</FormError>}
      <div className="max-w-sm">
        {me.has_password ? (
          <TextField
            id="delete-password"
            label="your password"
            type="password"
            autoComplete="current-password"
            autoFocus
            required
            value={confirmation}
            onChange={(e) => setConfirmation(e.target.value)}
          />
        ) : (
          <TextField
            id="delete-username"
            label={`type your username, ${me.username}`}
            autoComplete="off"
            autoFocus
            required
            value={confirmation}
            onChange={(e) => setConfirmation(e.target.value)}
          />
        )}
      </div>
      <div className="flex flex-wrap gap-3">
        <Button type="submit" variant="danger" disabled={isDeleting}>
          {isDeleting ? 'deleting…' : 'delete my account'}
        </Button>
        <Button variant="ghost" onClick={onCancel} disabled={isDeleting}>
          keep it
        </Button>
      </div>
    </form>
  );
};

const AccountPage = () => {
  const { data: me } = useMe();
  const [isOpen, setIsOpen] = useState(false);
  const { data: preview, isError, refetch } = useQuery('account-deletion', authAPI.previewDeletion, {
    enabled: isOpen,
    cacheTime: 0,
  });

  return (
    <>
      <PageHeader title="account" description={me && `Signed in as ${me.email || me.username}`} />
      <div className="space-y-6">
        {me?.has_password && (
          <>
            <TwoFactorCard me={me} />
            <PasswordCard />
          </>
        )}
        <Card>
          <CardHeader title="delete account" />
          {!isOpen ? (
            <div className="flex flex-col items-start gap-4 p-5">
              <p className="text-muted">
                Deletes your account and every inventory only you use. You'll see what goes before anything happens.
              </p>
              <Button variant="danger" onClick={() => setIsOpen(true)}>
                delete account…
              </Button>
            </div>
          ) : isError ? (
            <ErrorState what="your account" onRetry={() => refetch()} />
          ) : !preview ? (
            <SkeletonRows rows={2} />
          ) : preview.blocked.length > 0 ? (
            <div className="flex flex-col items-start gap-4 p-5">
              <p>
                You're the only owner of <strong className="font-medium">{preview.blocked.join(', ')}</strong>, and other
                people use it. Remove them first, then come back here.
              </p>
              <ButtonLink to="/members">go to members</ButtonLink>
            </div>
          ) : (
            <DeleteForm preview={preview} onCancel={() => setIsOpen(false)} />
          )}
        </Card>
      </div>
    </>
  );
};

export default AccountPage;
