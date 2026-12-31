import { ReactNode } from 'react';
import { useRole } from '../../hooks/useRole';
import { cx } from '../../lib/cx';
import type { Item } from '../../types';
import Pager, { Pagination } from '../common/Pager';
import { Card, ErrorState, SkeletonRows } from '../ui';
import ItemRow, { ITEM_COLUMNS } from './ItemRow';

interface ItemListProps {
  items: Item[] | undefined; // undefined while loading
  isError: boolean;
  onRetry: () => void;
  empty: ReactNode;
  pagination?: Pagination;
  onOpen?: (item: Item) => void;
}

const ItemList = ({ items, isError, onRetry, empty, pagination, onOpen }: ItemListProps) => {
  const { isBorrower } = useRole();
  return (
    <Card tone="green">
      {isError ? (
        <ErrorState what="items" onRetry={onRetry} />
      ) : !items ? (
        <SkeletonRows />
      ) : items.length === 0 ? (
        empty
      ) : (
        <>
          <div aria-hidden className={cx('hidden gap-x-6 border-b px-5 py-2.5 text-label text-muted lg:grid', ITEM_COLUMNS)}>
            <span>item</span>
            <span>place</span>
            <span className="text-right">qty</span>
            <span className="text-right">{!isBorrower && 'value'}</span>
          </div>
          <ul className="divide-y">
            {items.map((item) => (
              <ItemRow key={item.id} item={item} onOpen={onOpen} />
            ))}
          </ul>
          {pagination && <Pager {...pagination} />}
        </>
      )}
    </Card>
  );
};

export default ItemList;
