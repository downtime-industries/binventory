import { useNavigate } from 'react-router-dom';
import { useCheckedOutItems, useCheckInItem } from '../hooks/useItems';
import LocationPill from '../components/common/LocationPill';
import TagBadge from '../components/common/TagBadge';
import AuthenticatedImage from '../components/common/AuthenticatedImage';
import { ArrowUturnLeftIcon } from '@heroicons/react/24/outline';

const CheckedOutPage = () => {
  const { data: items = [], isLoading, error } = useCheckedOutItems();
  const checkInMutation = useCheckInItem();
  const navigate = useNavigate();

  const handleOpenItem = (itemId: number) => {
    navigate(`/?item=${itemId}`);
  };

  const handleCheckIn = async (e: React.MouseEvent, itemId: number) => {
    e.stopPropagation();
    try {
      await checkInMutation.mutateAsync({ id: itemId });
    } catch (err) {
      console.error('Failed to check in item:', err);
      alert('Failed to check in item. Please try again.');
    }
  };

  return (
    <div>
      <div className="mb-6">
        <h1 className="text-2xl font-bold">Checked Out Items</h1>
        <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">
          Items currently in use, unassigned from their bin. "Check In" puts an item back exactly
          where it came from - open an item for more options.
        </p>
      </div>

      {isLoading ? (
        <div className="space-y-4">
          {[...Array(3)].map((_, i) => (
            <div key={i} className="animate-pulse bg-white dark:bg-gray-800 rounded-lg shadow p-4">
              <div className="h-5 bg-gray-200 dark:bg-gray-700 rounded w-1/3 mb-2"></div>
              <div className="h-4 bg-gray-200 dark:bg-gray-700 rounded w-1/2"></div>
            </div>
          ))}
        </div>
      ) : error ? (
        <div className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-900 rounded-lg p-4 text-center">
          <p className="text-red-800 dark:text-red-400">
            Error loading checked-out items: {error instanceof Error ? error.message : 'Unknown error'}
          </p>
        </div>
      ) : items.length === 0 ? (
        <div className="bg-white dark:bg-gray-800 rounded-lg shadow p-8 text-center">
          <p className="text-gray-500 dark:text-gray-400">Nothing is checked out right now.</p>
        </div>
      ) : (
        <div className="space-y-4">
          {items.map((item) => {
            const origin = item.checked_out_from;
            const thumbnail = item.attachments?.[0];
            return (
              <div
                key={item.id}
                onClick={() => handleOpenItem(item.id)}
                className="bg-white dark:bg-gray-800 rounded-lg shadow p-4 hover:shadow-md transition-shadow cursor-pointer flex gap-4"
              >
                {thumbnail && (
                  <AuthenticatedImage
                    src={thumbnail.thumbnail_url}
                    alt={item.name}
                    className="w-16 h-16 flex-shrink-0 object-cover rounded-md border dark:border-gray-700"
                  />
                )}

                <div className="flex-grow min-w-0">
                  <div className="flex justify-between items-start gap-3">
                    <h2 className="text-lg font-medium">{item.name}</h2>
                    <button
                      onClick={(e) => handleCheckIn(e, item.id)}
                      disabled={checkInMutation.isLoading}
                      className="flex-shrink-0 flex items-center btn btn-primary text-sm"
                    >
                      <ArrowUturnLeftIcon className="h-4 w-4 mr-1" />
                      Check In
                    </button>
                  </div>

                  {item.checked_out_at && (
                    <p className="text-xs text-gray-500 dark:text-gray-400 mt-1">
                      Checked out {new Date(item.checked_out_at).toLocaleString()}
                    </p>
                  )}

                  {(origin?.area || origin?.container || origin?.bin) && (
                    <div className="flex flex-wrap items-center gap-2 mt-3">
                      <span className="text-xs text-gray-500 dark:text-gray-400">Belongs in:</span>
                      {origin?.area && <LocationPill location={origin.area} />}
                      {origin?.container && <LocationPill location={origin.container} />}
                      {origin?.bin && <LocationPill location={origin.bin} />}
                    </div>
                  )}

                  {item.tags && item.tags.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-1">
                      {item.tags.map((tag) => (
                        <TagBadge key={tag.id} tag={tag.name} />
                      ))}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default CheckedOutPage;
