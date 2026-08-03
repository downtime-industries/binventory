import { MouseEvent } from 'react';
import TagBadge from '../common/TagBadge';
import LocationPill from '../common/LocationPill';
import AuthenticatedImage from '../common/AuthenticatedImage';
import type { Item } from '../../types';

interface ItemCardProps {
  item: Item;
  onClick: () => void;
}

const ItemCard = ({ item, onClick }: ItemCardProps) => {
  const handleItemClick = (e: MouseEvent) => {
    // Only proceed if the click is directly on the card
    // and not on a child element that should handle its own click
    if (e.target === e.currentTarget ||
        (e.target as HTMLElement).classList.contains('card-clickable-area')) {
      onClick();
    }
  };

  const thumbnail = item.attachments?.[0];

  return (
    <div
      className="bg-white dark:bg-gray-800 rounded-lg shadow p-4 hover:shadow-md transition-shadow cursor-pointer flex gap-4"
      onClick={handleItemClick}
    >
      {thumbnail && (
        <AuthenticatedImage
          src={thumbnail.thumbnail_url}
          alt={item.name}
          className="w-16 h-16 flex-shrink-0 object-cover rounded-md border dark:border-gray-700 card-clickable-area"
        />
      )}

      <div className="flex-grow min-w-0">
        <div className="flex justify-between items-start card-clickable-area">
          <h2 className="text-lg font-medium card-clickable-area">{item.name}</h2>
          <span className="text-gray-600 dark:text-gray-300 text-sm card-clickable-area">
            Qty: {item.quantity}
          </span>
        </div>

        {item.description && (
          <p className="text-gray-600 dark:text-gray-300 mt-1 line-clamp-2 card-clickable-area">
            {item.description}
          </p>
        )}

        {item.checked_out_at ? (
          <div className="flex flex-wrap items-center gap-2 mt-3 card-clickable-area">
            <span className="pill bg-orange-100 text-orange-800 dark:bg-orange-900 dark:text-orange-200">
              Checked out
            </span>
            {item.checked_out_from?.area && <LocationPill location={item.checked_out_from.area} />}
            {item.checked_out_from?.container && <LocationPill location={item.checked_out_from.container} />}
            {item.checked_out_from?.bin && <LocationPill location={item.checked_out_from.bin} />}
          </div>
        ) : (
          <div className="flex flex-wrap gap-2 mt-3">
            {item.location?.area && <LocationPill location={item.location.area} />}
            {item.location?.container && <LocationPill location={item.location.container} />}
            {item.location?.bin && <LocationPill location={item.location.bin} />}
          </div>
        )}

        {item.tags && item.tags.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1">
            {/* Tag badges with built-in click propagation prevention */}
            {item.tags.map((tag) => (
              <TagBadge key={tag.id} tag={tag.name} />
            ))}
          </div>
        )}

        {item.cost > 0 && (
          <div className="mt-2 text-sm text-gray-500 dark:text-gray-400 card-clickable-area">
            Cost: ${item.cost.toFixed(2)}
          </div>
        )}
      </div>
    </div>
  );
};

export default ItemCard;
