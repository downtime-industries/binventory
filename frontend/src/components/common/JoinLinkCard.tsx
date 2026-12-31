import { useMutation, useQuery, useQueryClient } from 'react-query';
import { joinLinkAPI } from '../../api/api';
import { errorMessage } from '../../lib/errors';
import type { JoinLink } from '../../types';
import { Button, Card, CardHeader, ConfirmButton, ErrorState, SkeletonRows } from '../ui';
import CopyField from './CopyField';

// One link for all the borrowers, instead of an invitation each. Owners only.
const JoinLinkCard = () => {
  const queryClient = useQueryClient();
  const { data: link, isError, refetch } = useQuery('join-link', joinLinkAPI.get);
  const onSuccess = (next: JoinLink) => {
    queryClient.setQueryData('join-link', next);
  };
  const renew = useMutation<JoinLink, any, void>(joinLinkAPI.renew, { onSuccess });
  const turnOff = useMutation<JoinLink, any, void>(joinLinkAPI.turnOff, { onSuccess });
  const busy = renew.isLoading || turnOff.isLoading;
  const error = renew.error || turnOff.error;

  return (
    <Card className="mb-4">
      <CardHeader title="link for borrowers" />
      {isError ? (
        <ErrorState what="the link" onRetry={() => refetch()} />
      ) : !link ? (
        <SkeletonRows rows={1} />
      ) : (
        <div className="space-y-4 p-5">
          <p className="max-w-prose text-sm text-muted">
            One link for everyone. Whoever opens it can join as a borrower, so share it only with people you'd lend to,
            or put the code up on the wall.
          </p>
          {link.url && link.qr ? (
            <>
              <div className="flex flex-wrap items-start gap-4">
                <img src={link.qr} alt="QR code for the link" className="h-40 w-40 rounded-md bg-white" />
                <div className="min-w-0 flex-1 basis-64">
                  <CopyField label="Anyone with this link can join as a borrower." value={link.url} />
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <a href={link.qr} download="join-code.svg" className="link mr-2 text-sm">
                  download the code
                </a>
                <ConfirmButton
                  confirmLabel="press again: the old link stops working"
                  onConfirm={() => renew.mutate()}
                  disabled={busy}
                >
                  replace the link
                </ConfirmButton>
                <ConfirmButton confirmLabel="press again to turn it off" onConfirm={() => turnOff.mutate()} disabled={busy}>
                  turn it off
                </ConfirmButton>
              </div>
            </>
          ) : (
            <Button variant="primary" onClick={() => renew.mutate()} disabled={busy}>
              make a link
            </Button>
          )}
          {error && (
            <p role="alert" className="text-sm text-danger">
              {errorMessage(error, "Couldn't change the link. Please try again.")}
            </p>
          )}
        </div>
      )}
    </Card>
  );
};

export default JoinLinkCard;
