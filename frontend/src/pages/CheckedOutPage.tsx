import { useState } from 'react';
import { Link } from 'react-router-dom';
import Pager from '../components/common/Pager';
import PlacePath from '../components/common/PlacePath';
import CheckInButton from '../components/items/CheckInButton';
import { ItemThumb } from '../components/items/ItemRow';
import { Card, CardHeader, EmptyState, ErrorState, Field, PageHeader, SkeletonRows } from '../components/ui';
import { useToast } from '../context/ToastContext';
import { useCheckedOutItems } from '../hooks/useItems';
import { useLoanDays, useLoans, useSetLoanDays } from '../hooks/useLoans';
import { useRole } from '../hooks/useRole';
import { errorMessage } from '../lib/errors';
import { formatAgo, formatDate, formatDateTime, plural } from '../lib/format';
import { useOverlayLinks } from '../lib/links';
import { counted, dueLabel, isOverdue, openLoans } from '../lib/loans';

const HISTORY_PER_PAGE = 20;
const LENGTHS = [1, 3, 7, 14, 21, 30, 60, 90];

const History = () => {
  const { isBorrower } = useRole();
  const { itemLink } = useOverlayLinks();
  const [page, setPage] = useState(1);
  const { data, isError, refetch } = useLoans({
    status: 'returned',
    skip: (page - 1) * HISTORY_PER_PAGE,
    limit: HISTORY_PER_PAGE,
  });
  if (data?.total === 0) return null;

  return (
    <Card className="mt-4">
      <CardHeader title="returned" />
      {isError ? (
        <ErrorState what="the history" onRetry={() => refetch()} />
      ) : !data ? (
        <SkeletonRows rows={2} />
      ) : (
        <>
          <ul className="divide-y">
            {data.loans.map((loan) => (
              <li key={loan.id} className="px-5 py-3">
                <p className="break-words">
                  {loan.item_id ? (
                    <Link to={itemLink(loan.item_id)} className="font-medium hover:underline">
                      {counted(loan)}
                    </Link>
                  ) : (
                    <span className="font-medium">{counted(loan)}</span>
                  )}
                  {!isBorrower && loan.borrower_name && <span className="text-muted">, {loan.borrower_name}</span>}
                </p>
                <p className="text-sm text-muted">
                  {formatDate(loan.taken_at)} to {loan.returned_at && formatDate(loan.returned_at)}
                </p>
              </li>
            ))}
          </ul>
          <Pager page={page} perPage={HISTORY_PER_PAGE} total={data.total} onChange={setPage} />
        </>
      )}
    </Card>
  );
};

const LoanLength = () => {
  const { data: days, isSuccess } = useLoanDays();
  const save = useSetLoanDays();
  const showToast = useToast();
  if (!isSuccess) return null;
  // One set through the API may not be in the list.
  const lengths = days && !LENGTHS.includes(days) ? [...LENGTHS, days].sort((a, b) => a - b) : LENGTHS;

  return (
    <Card className="mt-4">
      <CardHeader title="lending" />
      <div className="max-w-md p-5">
        <Field id="loan-days" label="things are due back after" hint="Borrowers can't keep things longer than this.">
          <select
            id="loan-days"
            className="input"
            value={days ?? ''}
            disabled={save.isLoading}
            onChange={(e) =>
              save.mutate(e.target.value ? Number(e.target.value) : null, {
                onSuccess: () => showToast('Saved. It applies from the next check-out.'),
                onError: (err) =>
                  showToast(errorMessage(err, "Couldn't save that. Please try again."), { error: true }),
              })
            }
          >
            <option value="">no due date</option>
            {lengths.map((n) => (
              <option key={n} value={n}>
                {plural(n, 'day')}
              </option>
            ))}
          </select>
        </Field>
      </div>
    </Card>
  );
};

const CheckedOutPage = () => {
  const { isBorrower, isOwner } = useRole();
  const { data, isError, refetch } = useCheckedOutItems();
  const { itemLink } = useOverlayLinks();
  const loans = data && openLoans(data, isBorrower);
  const overdue = loans?.filter(({ loan }) => isOverdue(loan)).length;

  return (
    <>
      <PageHeader
        title={isBorrower ? 'borrowed' : 'checked out'}
        description={
          isBorrower
            ? 'Things you have borrowed. Check one in once you have put it back.'
            : 'Who has what. Checking in puts an item back where it came from; open it to put it somewhere else.'
        }
      />
      {!!overdue && (
        <p role="status" className="mb-4 text-danger">
          {overdue} overdue
        </p>
      )}
      <Card tone="green">
        {isError ? (
          <ErrorState what="checked-out items" onRetry={() => refetch()} />
        ) : !loans ? (
          <SkeletonRows />
        ) : loans.length === 0 ? (
          <EmptyState title={isBorrower ? "You haven't borrowed anything" : 'Everything is where it belongs'}>
            {isBorrower
              ? 'Find something in items, open it and check it out. It waits here until you bring it back.'
              : 'When someone takes something, open the item and check it out. It waits here until it comes back.'}
          </EmptyState>
        ) : (
          <ul className="divide-y">
            {loans.map(({ item, loan }) => {
              const due = dueLabel(loan);
              const who = !isBorrower && loan.borrower_name;
              // Where it goes back to, whether or not some are still there.
              const home = item.checked_out_from ?? item.location;
              return (
                <li key={loan.id} className="relative flex items-center gap-4 px-5 py-3 hover:bg-raised">
                  <ItemThumb item={item} />
                  <div className="min-w-0 flex-1">
                    <Link to={itemLink(item.id)} className="break-words font-medium after:absolute after:inset-0">
                      {counted(loan, item.name)}
                    </Link>
                    {(due || who) && (
                      <p className="break-words text-sm">
                        {who}
                        {who && due && ', '}
                        {due && <span className={isOverdue(loan) ? 'text-danger' : undefined}>{due}</span>}
                      </p>
                    )}
                    <p className="text-sm text-muted">
                      <time title={formatDateTime(loan.taken_at)}>taken {formatAgo(loan.taken_at)}</time>
                      {home && (
                        <>
                          {' from '}
                          <PlacePath place={home} />
                        </>
                      )}
                    </p>
                  </div>
                  <CheckInButton itemId={item.id} loan={loan} />
                </li>
              );
            })}
          </ul>
        )}
      </Card>
      <History />
      {isOwner && <LoanLength />}
    </>
  );
};

export default CheckedOutPage;
