import { useState } from 'react';
import { useQuery } from 'react-query';
import { membersAPI, peopleAPI } from '../../api/api';
import { useCheckOutItem } from '../../hooks/useItems';
import { useLoanDays } from '../../hooks/useLoans';
import { errorMessage } from '../../lib/errors';
import { formatNumber } from '../../lib/format';
import { today } from '../../lib/loans';
import type { Item, ItemCheckOut } from '../../types';
import { Button, TextField } from '../ui';

interface CheckOutFormProps {
  item: Item;
  onDone: () => void;
}

const useTaking = ({ item, onDone }: CheckOutFormProps) => {
  // Most people take one, so nobody ends up with all of them by accident.
  const [quantity, setQuantity] = useState('1');
  const checkOut = useCheckOutItem();
  const several = item.available > 1;

  const take = (data: ItemCheckOut) =>
    checkOut.mutate({ id: item.id, data: { ...data, quantity: several ? Number(quantity) : 1 } }, { onSuccess: onDone });

  const quantityField = several && (
    <TextField
      id="take-quantity"
      label="how many"
      type="number"
      inputMode="numeric"
      min="1"
      max={item.available}
      step="1"
      required
      autoFocus
      hint={`${formatNumber(item.available)} here.`}
      value={quantity}
      onChange={(e) => setQuantity(e.target.value)}
    />
  );

  const error = checkOut.isError && (
    <p role="alert" className="mt-3 text-sm text-danger">
      {errorMessage(checkOut.error, "Couldn't check it out. Please try again.")}
    </p>
  );

  return { take, quantityField, error, isLoading: checkOut.isLoading };
};

const FORM = 'rounded-md border border-dashed border-green p-4';

// Taking some of several. One of a kind needs no form.
export const TakeForm = (props: CheckOutFormProps) => {
  const { take, quantityField, error, isLoading } = useTaking(props);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        take({});
      }}
      className={FORM}
    >
      <div className="max-w-[12rem]">{quantityField}</div>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button type="submit" variant="primary" disabled={isLoading}>
          {isLoading ? 'checking out…' : 'check out'}
        </Button>
        <Button onClick={props.onDone}>never mind</Button>
      </div>
      {error}
    </form>
  );
};

// Lending to someone: a member picked from the list, or any name at all.
export const LendForm = (props: CheckOutFormProps) => {
  const { data: members } = useQuery('members', membersAPI.list);
  const { data: people } = useQuery('people', peopleAPI.list);
  const { data: loanDays } = useLoanDays();
  const [borrower, setBorrower] = useState('');
  const [dueOn, setDueOn] = useState<string | null>(null);
  const { take, quantityField, error, isLoading } = useTaking(props);
  // The usual length, until they choose something else.
  const due = dueOn ?? (loanDays ? today(loanDays) : '');

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        take({ borrower: borrower.trim(), due_on: due || null });
      }}
      className={FORM}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        {quantityField}
        <TextField
          id="borrower"
          label="who's taking it"
          list="borrower-members"
          required
          autoFocus={!quantityField}
          maxLength={200}
          autoComplete="off"
          hint="Pick someone, or type anyone's name."
          value={borrower}
          onChange={(e) => setBorrower(e.target.value)}
        />
        <datalist id="borrower-members">
          {members?.map((member) => (
            <option key={member.user_id} value={member.email ?? member.username}>
              {member.name ?? undefined}
            </option>
          ))}
          {people?.map((person) => <option key={`p${person.id}`} value={person.name} />)}
        </datalist>
        <TextField
          id="due-on"
          label="due back"
          type="date"
          min={today()}
          hint="Leave empty for no due date."
          value={due}
          onChange={(e) => setDueOn(e.target.value)}
        />
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button type="submit" variant="primary" disabled={isLoading || !borrower.trim()}>
          {isLoading ? 'lending…' : 'lend it'}
        </Button>
        <Button onClick={props.onDone}>never mind</Button>
      </div>
      {error}
    </form>
  );
};
