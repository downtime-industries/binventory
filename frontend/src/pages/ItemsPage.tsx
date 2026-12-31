import { useSearchParams } from 'react-router-dom';
import { XMarkIcon } from '@heroicons/react/24/outline';
import ItemList from '../components/items/ItemList';
import { Button, ButtonLink, EmptyState, PageHeader } from '../components/ui';
import { itemsAPI } from '../api/api';
import { useItems } from '../hooks/useItems';
import { useLocationById } from '../hooks/useLocationDetail';
import { useRole } from '../hooks/useRole';
import { plural } from '../lib/format';
import { useOverlayLinks } from '../lib/links';
import type { ItemSort } from '../types';

const PER_PAGE = 25;

const SORTS: Record<ItemSort, string> = {
  relevance: 'best match',
  newest: 'newest first',
  updated: 'recently changed',
  name: 'name',
  quantity: 'most units',
  value: 'highest value',
};

const ItemsPage = () => {
  const [params, setParams] = useSearchParams();
  const { newItemLink } = useOverlayLinks();
  const { isBorrower } = useRole();

  const search = params.get('search') || undefined;
  const tag = params.get('tag') || undefined;
  const locationId = Number(params.get('location_id')) || undefined;
  const unplaced = params.has('unplaced') || undefined;
  const sortParam = params.get('sort') ?? '';
  const defaultSort = search ? 'relevance' : 'newest';
  const isSort = sortParam in SORTS && (search || sortParam !== 'relevance');
  const sort = (isSort ? sortParam : defaultSort) as ItemSort;
  const page = Math.max(1, Number(params.get('page')) || 1);

  const { data: location } = useLocationById(locationId);
  const { data, isError, refetch } = useItems({
    search,
    tag,
    location_id: locationId,
    unplaced,
    sort,
    skip: (page - 1) * PER_PAGE,
    limit: PER_PAGE,
  });

  const setParam = (key: string, value: string | null) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== 'page') next.delete('page');
    setParams(next);
  };

  const filters = [
    search && { key: 'search', label: `matching “${search}”` },
    tag && { key: 'tag', label: `tagged ${tag}` },
    locationId && { key: 'location_id', label: `in ${location?.name ?? '…'}` },
    unplaced && { key: 'unplaced', label: 'without a place' },
  ].filter((f): f is { key: string; label: string } => !!f);

  return (
    <>
      <PageHeader
        title="items"
        action={
          <div className="flex flex-wrap items-center gap-4">
            {!isBorrower && <ButtonLink to="/labels?show=items">print QR labels</ButtonLink>}
            <label className="flex items-center gap-3 text-sm text-muted">
              <span className="whitespace-nowrap">sort by</span>
              <select value={sort} onChange={(e) => setParam('sort', e.target.value)} className="input">
                {Object.entries(SORTS)
                  .filter(([value]) => (!isBorrower || value !== 'value') && (search || value !== 'relevance'))
                  .map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
          </div>
        }
      />

      <div className="mb-4 flex min-h-[32px] flex-wrap items-center gap-2 text-sm">
        <span className="mr-1 text-muted" role="status">
          {data ? plural(data.total, 'item') : 'loading…'}
        </span>
        {filters.map(({ key, label }) => (
          <button
            key={key}
            onClick={() => setParam(key, null)}
            aria-label={`Remove filter: ${label}`}
            className="inline-flex min-h-[32px] max-w-full items-center gap-2 rounded-sm border border-blue-ink px-3 text-blue-ink hover:bg-raised"
          >
            <span className="truncate">{label}</span>
            <XMarkIcon className="h-3.5 w-3.5 flex-none" aria-hidden />
          </button>
        ))}
      </div>

      <ItemList
        items={data?.items}
        isError={isError}
        onRetry={() => refetch()}
        onOpen={(item) => data?.search_id && itemsAPI.recordSearchClick(data.search_id, item.id)}
        pagination={{
          page,
          perPage: PER_PAGE,
          total: data?.total ?? 0,
          onChange: (next) => {
            setParam('page', next > 1 ? String(next) : null);
            window.scrollTo({ top: 0 });
          },
        }}
        empty={
          filters.length > 0 ? (
            <EmptyState title="Nothing matches" action={<Button onClick={() => setParams({})}>show all items</Button>}>
              No items fit these filters. Remove one, or start over.
            </EmptyState>
          ) : (
            <EmptyState
              title="No items yet"
              action={
                !isBorrower && (
                  <ButtonLink to={newItemLink()} variant="primary">
                    add item
                  </ButtonLink>
                )
              }
            />
          )
        }
      />
    </>
  );
};

export default ItemsPage;
