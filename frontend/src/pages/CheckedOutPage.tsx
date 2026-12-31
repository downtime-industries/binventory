import { Link } from 'react-router-dom';
import PlacePath from '../components/common/PlacePath';
import CheckInButton from '../components/items/CheckInButton';
import { ItemThumb } from '../components/items/ItemRow';
import { Card, EmptyState, ErrorState, PageHeader, SkeletonRows } from '../components/ui';
import { useCheckedOutItems } from '../hooks/useItems';
import { formatAgo, formatDateTime } from '../lib/format';
import { useOverlayLinks } from '../lib/links';

const CheckedOutPage = () => {
  const { data, isError, refetch } = useCheckedOutItems();
  const { itemLink } = useOverlayLinks();

  return (
    <>
      <PageHeader
        title="checked out"
        description="Things in use, away from their place. Checking in puts an item back where it came from; open it to put it somewhere else."
      />
      <Card tone="green">
        {isError ? (
          <ErrorState what="checked-out items" onRetry={() => refetch()} />
        ) : !data ? (
          <SkeletonRows />
        ) : data.length === 0 ? (
          <EmptyState title="Everything is where it belongs">
            When you take something to use it, open the item and check it out. It waits here until you put it back.
          </EmptyState>
        ) : (
          <ul className="divide-y">
            {data.map((item) => (
              <li key={item.id} className="relative flex items-center gap-4 px-5 py-3 hover:bg-raised">
                <ItemThumb item={item} />
                <div className="min-w-0 flex-1">
                  <Link to={itemLink(item.id)} className="break-words font-medium after:absolute after:inset-0">
                    {item.name}
                  </Link>
                  <p className="text-sm text-muted">
                    {item.checked_out_at && (
                      <time title={formatDateTime(item.checked_out_at)}>taken {formatAgo(item.checked_out_at)}</time>
                    )}
                    {item.checked_out_from && (
                      <>
                        {' from '}
                        <PlacePath place={item.checked_out_from} />
                      </>
                    )}
                  </p>
                </div>
                <CheckInButton item={item} />
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
};

export default CheckedOutPage;
