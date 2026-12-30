import { ReactNode } from 'react';
import { ChevronLeftIcon, ChevronRightIcon } from '@heroicons/react/24/outline';
import { cx } from '../../lib/cx';
import { formatNumber } from '../../lib/format';
import type { Item } from '../../types';
import { Card, ErrorState, IconButton, SkeletonRows } from '../ui';
import ItemRow, { ITEM_COLUMNS } from './ItemRow';

interface Pagination {
  page: number;
  perPage: number;
  total: number;
  onChange: (page: number) => void;
}

interface ItemListProps {
  items: Item[] | undefined; // undefined while loading
  isError: boolean;
  onRetry: () => void;
  empty: ReactNode;
  pagination?: Pagination;
}

const Pager = ({ page, perPage, total, onChange }: Pagination) => {
  const lastPage = Math.max(1, Math.ceil(total / perPage));
  if (lastPage === 1) return null;
  const first = (page - 1) * perPage + 1;
  return (
    <nav aria-label="Pages" className="flex items-center justify-end gap-2 border-t px-3 py-2 text-sm text-muted">
      <span className="mr-2">
        {formatNumber(first)} to {formatNumber(Math.min(total, page * perPage))} of {formatNumber(total)}
      </span>
      <IconButton label="Previous page" icon={ChevronLeftIcon} disabled={page <= 1} onClick={() => onChange(page - 1)} />
      <IconButton
        label="Next page"
        icon={ChevronRightIcon}
        disabled={page >= lastPage}
        onClick={() => onChange(page + 1)}
      />
    </nav>
  );
};

const ItemList = ({ items, isError, onRetry, empty, pagination }: ItemListProps) => (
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
          <span className="text-right">value</span>
        </div>
        <ul className="divide-y">
          {items.map((item) => (
            <ItemRow key={item.id} item={item} />
          ))}
        </ul>
        {pagination && <Pager {...pagination} />}
      </>
    )}
  </Card>
);

export default ItemList;
