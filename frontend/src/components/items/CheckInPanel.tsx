import { useState } from 'react';
import { useCheckInItem } from '../../hooks/useItems';
import { errorMessage } from '../../lib/errors';
import { formatDateTime } from '../../lib/format';
import PlacePath from '../common/PlacePath';
import { Button } from '../ui';
import PlaceFields from './PlaceFields';
import type { Item } from '../../types';

// Shown for a checked-out item - "check in" alone puts it back exactly where
// checked_out_from says it came from (an empty check-in request), or "put it
// elsewhere" reveals a place form pre-filled with that same origin so only
// the level(s) actually being changed need editing.
const CheckInPanel = ({ item }: { item: Item }) => {
  const origin = item.checked_out_from;
  const [showOverride, setShowOverride] = useState(false);
  const [place, setPlace] = useState({
    area: origin?.area?.name ?? '',
    container: origin?.container?.name ?? '',
    bin: origin?.bin?.name ?? '',
  });
  const checkIn = useCheckInItem();

  return (
    <div className="rounded-md border border-dashed border-green p-4">
      <p className="font-medium">checked out</p>
      <p className="mt-1 text-sm text-muted">
        {item.checked_out_at && `Since ${formatDateTime(item.checked_out_at)}. `}
        {origin ? (
          <>
            Belongs in <PlacePath place={origin} />
          </>
        ) : (
          "It had no place when it was taken."
        )}
      </p>

      <div className="mt-4 flex flex-wrap gap-2">
        <Button variant="primary" onClick={() => checkIn.mutate({ id: item.id })} disabled={checkIn.isLoading}>
          {checkIn.isLoading ? 'checking in…' : 'check in'}
        </Button>
        <Button onClick={() => setShowOverride((v) => !v)} aria-expanded={showOverride}>
          {showOverride ? 'never mind' : 'put it elsewhere'}
        </Button>
      </div>

      {showOverride && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            checkIn.mutate({ id: item.id, data: place });
          }}
          className="mt-4 space-y-4"
        >
          <PlaceFields idPrefix="checkin" value={place} onChange={setPlace} />
          <Button type="submit" disabled={checkIn.isLoading}>
            check in here
          </Button>
        </form>
      )}

      {checkIn.isError && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {errorMessage(checkIn.error, "Couldn't check the item in. Please try again.")}
        </p>
      )}
    </div>
  );
};

export default CheckInPanel;
