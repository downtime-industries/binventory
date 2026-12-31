import { Link } from 'react-router-dom';
import { cx } from '../../lib/cx';
import { formatMoney, formatNumber } from '../../lib/format';
import { useOverlayLinks } from '../../lib/links';
import type { Item } from '../../types';
import AuthenticatedImage from '../common/AuthenticatedImage';
import PlacePath from '../common/PlacePath';
import TagBadge from '../common/TagBadge';

export const ItemThumb = ({ item }: { item: Item }) => {
  const photo = item.attachments[0];
  return photo ? (
    <AuthenticatedImage
      src={photo.thumbnail_url}
      alt=""
      className={cx(
        'h-11 w-11 flex-none rounded border object-cover',
        item.checked_out_at && 'border-dashed border-green'
      )}
    />
  ) : (
    <span
      className={cx(
        'flex h-11 w-11 flex-none items-center justify-center rounded border text-title font-light text-muted',
        // An empty slot: the thing itself isn't here.
        item.checked_out_at && 'border-dashed border-green'
      )}
    >
      {!item.checked_out_at && <span aria-hidden>{Array.from(item.name)[0]}</span>}
    </span>
  );
};

// Column template shared with the header row in ItemList.
export const ITEM_COLUMNS = 'lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_72px_104px]';

const ItemRow = ({ item, onOpen }: { item: Item; onOpen?: (item: Item) => void }) => {
  const { itemLink } = useOverlayLinks();

  return (
    <li
      className={cx(
        'relative grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-6 gap-y-1 px-5 py-3 transition-colors hover:bg-raised',
        ITEM_COLUMNS
      )}
    >
      <div className="flex min-w-0 items-center gap-4">
        <ItemThumb item={item} />
        <div className="min-w-0">
          {/* Stretched over the row, so the whole row opens the item. */}
          <Link
            to={itemLink(item.id)}
            onClick={() => onOpen?.(item)}
            className="line-clamp-2 break-words font-medium after:absolute after:inset-0"
          >
            {item.name}
          </Link>
          {item.tags.length > 0 && (
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {item.tags.map((tag) => (
                <TagBadge key={tag.id} tag={tag.name} />
              ))}
            </div>
          )}
        </div>
      </div>
      <p className="order-last col-span-2 pl-[60px] text-sm lg:order-none lg:col-span-1 lg:pl-0">
        {item.checked_out_at ? (
          <>
            <span className="text-green-ink">checked out</span>
            {item.checked_out_from && (
              <span className="text-muted">
                {' '}
                from <PlacePath place={item.checked_out_from} />
              </span>
            )}
          </>
        ) : (
          <>
            <PlacePath place={item.location} />
            {item.loans.length > 0 && (
              <span className="text-green-ink">, {formatNumber(item.quantity - item.available)} checked out</span>
            )}
          </>
        )}
      </p>
      <p className="text-right">
        <span className="text-muted lg:sr-only">qty </span>
        {formatNumber(item.quantity)}
      </p>
      <p className="hidden text-right text-muted lg:block">
        {item.cost > 0 && formatMoney(item.cost * item.quantity)}
      </p>
    </li>
  );
};

export default ItemRow;
