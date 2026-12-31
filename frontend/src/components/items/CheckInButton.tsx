import { useCheckInItem } from '../../hooks/useItems';
import { useToast } from '../../context/ToastContext';
import { errorMessage } from '../../lib/errors';
import { counted } from '../../lib/loans';
import type { Loan } from '../../types';
import { Button } from '../ui';

// One-press return of everything in a loan, to wherever it was taken from.
const CheckInButton = ({ itemId, loan }: { itemId: number; loan: Loan }) => {
  const checkIn = useCheckInItem();
  const showToast = useToast();
  const what = counted(loan);

  return (
    <Button
      className="relative z-10"
      disabled={checkIn.isLoading}
      aria-label={`Check in ${what}`}
      onClick={() =>
        checkIn.mutate(
          { id: itemId, data: { loan_id: loan.id } },
          {
            onSuccess: () => showToast(`Checked in ${what}`),
            onError: (err) =>
              showToast(errorMessage(err, `Couldn't check in ${what}. Please try again.`), { error: true }),
          }
        )
      }
    >
      check in
    </Button>
  );
};

export default CheckInButton;
