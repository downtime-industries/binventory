import { useState } from 'react';
import { useCheckInItem } from '../../hooks/useItems';
import { useChangeDueDate } from '../../hooks/useLoans';
import { useRole } from '../../hooks/useRole';
import { errorMessage } from '../../lib/errors';
import { formatDateTime, formatNumber } from '../../lib/format';
import { dueLabel, isOverdue, today } from '../../lib/loans';
import { Button, TextField } from '../ui';
import PlaceFields from './PlaceFields';
import type { Item, Loan } from '../../types';

const DueDateForm = ({ loan, onDone }: { loan: Loan; onDone: () => void }) => {
  const [dueOn, setDueOn] = useState(loan.due_on ?? '');
  const change = useChangeDueDate();
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        change.mutate({ id: loan.id, dueOn: dueOn || null }, { onSuccess: onDone });
      }}
      className="mt-4 flex flex-wrap items-end gap-2"
    >
      <TextField
        id={`new-due-on-${loan.id}`}
        label="due back"
        type="date"
        min={today()}
        value={dueOn}
        onChange={(e) => setDueOn(e.target.value)}
      />
      <Button type="submit" disabled={change.isLoading}>
        save date
      </Button>
      {change.isError && (
        <p role="alert" className="w-full text-sm text-danger">
          {errorMessage(change.error, "Couldn't change the date. Please try again.")}
        </p>
      )}
    </form>
  );
};

const whoHas = (item: Item, loan: Loan) => {
  const count = item.quantity > 1 ? formatNumber(loan.quantity) : '';
  if (loan.mine) return `you have ${count || 'this'}`;
  if (loan.borrower_name) return `${count && `${count} `}with ${loan.borrower_name}`;
  return `${count && `${count} `}checked out`;
};

// One loan, with what it takes to bring it back: all of it or some, to where
// it came from or, while none are left there, somewhere else.
const LoanCard = ({ item, loan }: { item: Item; loan: Loan }) => {
  const { isBorrower } = useRole();
  const { checked_out_from: origin } = item;
  const [open, setOpen] = useState<'place' | 'due' | null>(null);
  const [quantity, setQuantity] = useState(String(loan.quantity));
  const [place, setPlace] = useState({
    area: origin?.area?.name ?? '',
    container: origin?.container?.name ?? '',
    bin: origin?.bin?.name ?? '',
  });
  const checkIn = useCheckInItem();
  const due = dueLabel(loan);
  const toggle = (which: 'place' | 'due') => setOpen((now) => (now === which ? null : which));
  const back = { loan_id: loan.id, quantity: loan.quantity > 1 ? Number(quantity) : 1 };

  return (
    <li className="rounded-md border border-dashed border-green p-4">
      <p className="break-words font-medium">
        {whoHas(item, loan)}
        {due && <span className={isOverdue(loan) ? 'text-danger' : 'font-normal text-muted'}>, {due}</span>}
      </p>
      <p className="mt-1 text-sm text-muted">since {formatDateTime(loan.taken_at)}</p>

      {(!isBorrower || loan.mine) && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            checkIn.mutate({ id: item.id, data: open === 'place' ? { ...back, ...place } : back });
          }}
        >
          {open === 'place' && (
            <div className="mt-4 space-y-4">
              <PlaceFields idPrefix={`checkin-${loan.id}`} value={place} onChange={setPlace} />
            </div>
          )}
          <div className="mt-4 flex flex-wrap items-end gap-2">
            {loan.quantity > 1 && (
              <div className="w-24">
                <TextField
                  id={`back-${loan.id}`}
                  label="how many"
                  type="number"
                  inputMode="numeric"
                  min="1"
                  max={loan.quantity}
                  step="1"
                  required
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                />
              </div>
            )}
            <Button type="submit" variant="primary" disabled={checkIn.isLoading}>
              {checkIn.isLoading ? 'checking in…' : open === 'place' ? 'check in here' : 'check in'}
            </Button>
            {!isBorrower && (
              <>
                {item.checked_out_at && (
                  <Button onClick={() => toggle('place')} aria-expanded={open === 'place'}>
                    {open === 'place' ? 'never mind' : 'put it elsewhere'}
                  </Button>
                )}
                <Button onClick={() => toggle('due')} aria-expanded={open === 'due'}>
                  {open === 'due' ? 'never mind' : loan.due_on ? 'change due date' : 'set due date'}
                </Button>
              </>
            )}
          </div>
        </form>
      )}

      {open === 'due' && <DueDateForm loan={loan} onDone={() => setOpen(null)} />}

      {checkIn.isError && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {errorMessage(checkIn.error, "Couldn't check it in. Please try again.")}
        </p>
      )}
    </li>
  );
};

// Who has some of an item. Borrowers see theirs, and the others only once
// none are left, to know when one might be back.
const LoansPanel = ({ item }: { item: Item }) => {
  const { isBorrower } = useRole();
  const loans = item.loans.filter((loan) => !isBorrower || loan.mine || !item.available);
  if (!loans.length) return null;
  return (
    <ul className="space-y-3">
      {loans.map((loan) => (
        // A new count starts the form afresh.
        <LoanCard key={`${loan.id}-${loan.quantity}`} item={item} loan={loan} />
      ))}
    </ul>
  );
};

export default LoansPanel;
