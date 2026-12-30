import { useCheckInItem } from '../../hooks/useItems';
import { useToast } from '../../context/ToastContext';
import { errorMessage } from '../../lib/errors';
import type { Item } from '../../types';
import { Button } from '../ui';

// One-press return to wherever the item was taken from.
const CheckInButton = ({ item }: { item: Item }) => {
  const checkIn = useCheckInItem();
  const showToast = useToast();

  return (
    <Button
      className="relative z-10"
      disabled={checkIn.isLoading}
      aria-label={`Check in ${item.name}`}
      onClick={() =>
        checkIn.mutate(
          { id: item.id },
          {
            onSuccess: () => showToast(`${item.name} is back`),
            onError: (err) =>
              showToast(errorMessage(err, `Couldn't check in ${item.name}. Please try again.`), { error: true }),
          }
        )
      }
    >
      check in
    </Button>
  );
};

export default CheckInButton;
