import { Link, Navigate, useLocation } from 'react-router-dom';
import { PlusIcon } from '@heroicons/react/24/outline';
import CheckInButton from '../components/items/CheckInButton';
import { ItemThumb } from '../components/items/ItemRow';
import StorageBoard, { boardKeys } from '../components/locations/StorageBoard';
import { DotScale, itemsPerDot } from '../components/locations/StorageKey';
import PlacePath from '../components/common/PlacePath';
import TagBadge from '../components/common/TagBadge';
import { ButtonLink, Card, CardHeader, EmptyState, ErrorState, PageHeader, Readouts, SkeletonRows } from '../components/ui';
import { useWorkspace } from '../context/WorkspaceContext';
import { useCheckedOutItems, useItems, useStats } from '../hooks/useItems';
import { useRole } from '../hooks/useRole';
import { useLocations } from '../hooks/useLocations';
import { useTags } from '../hooks/useTags';
import { counted, dueLabel, isOverdue, openLoans } from '../lib/loans';
import { formatAgo, formatNumber, formatWholeMoney, plural } from '../lib/format';
import { useOverlayLinks } from '../lib/links';

const RECENT_LIMIT = 6;
const OUT_LIMIT = 4;
const TAG_LIMIT = 14;

const DashboardPage = () => {
  const { search } = useLocation();
  const { workspaceId, memberships } = useWorkspace();
  const { itemLink, newItemLink } = useOverlayLinks();
  const { isBorrower } = useRole();
  const stats = useStats();
  const locations = useLocations();
  const recent = useItems({ limit: RECENT_LIMIT });
  const checkedOut = useCheckedOutItems();
  const out = checkedOut.data && openLoans(checkedOut.data, isBorrower);
  const tags = useTags();

  // The item list used to live at "/", so old filtered links still land here.
  const params = new URLSearchParams(search);
  if (['search', 'tag', 'location_id'].some((key) => params.has(key))) {
    return <Navigate to={`/items${search}`} replace />;
  }

  // Only worth naming when there's more than one to be in.
  const workspaceName =
    memberships.length > 1 ? memberships.find((m) => m.workspace.id === workspaceId)?.workspace.name : undefined;
  const s = stats.data;

  if (s?.item_count === 0 && !isBorrower) {
    return (
      <>
        <PageHeader title="dashboard" description={workspaceName} />
        <Card tone="green">
          <EmptyState
            title="Nothing in here yet"
            action={
              <ButtonLink to={newItemLink()} variant="primary" icon={PlusIcon}>
                add your first item
              </ButtonLink>
            }
          >
            Add something you own and say where it lives: an area like Garage, a container like Shelf A, a bin if you use
            them. Places are created as you name them, and this page fills in from there.
          </EmptyState>
        </Card>
      </>
    );
  }

  const topTags = [...(tags.data ?? [])]
    .filter((t) => t.item_count > 0)
    .sort((a, b) => b.item_count - a.item_count)
    .slice(0, TAG_LIMIT);

  return (
    <>
      <PageHeader title="dashboard" description={workspaceName} />

      {stats.isError ? (
        <Card>
          <ErrorState what="your totals" onRetry={() => stats.refetch()} />
        </Card>
      ) : (
        <Readouts
          tone="green"
          readouts={[
            { label: 'items', value: s && formatNumber(s.item_count), to: '/items' },
            { label: 'units', value: s && formatNumber(s.total_quantity) },
            ...(isBorrower
              ? []
              : [
                  {
                    label: 'value',
                    value: s && formatWholeMoney(s.total_value),
                    hint: 'quantity × cost each',
                    to: '/items?sort=value',
                  },
                ]),
            {
              label: isBorrower ? 'borrowed' : 'checked out',
              value: s && formatNumber(s.checked_out_count),
              lit: !!s?.checked_out_count,
              to: '/checked-out',
            },
          ]}
        >
          {!!s?.unplaced_count && (
            <div className="flex flex-wrap items-center justify-between gap-3 border-t px-4 py-3 sm:px-6">
              <p>{plural(s.unplaced_count, 'item')} without a place</p>
              <ButtonLink to="/items?unplaced=1">sort them out</ButtonLink>
            </div>
          )}
        </Readouts>
      )}

      <div className="mt-4 grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
        <Card tone="blue">
          <CardHeader title={<Link to="/locations">storage</Link>} action={locations.data && <DotScale perDot={itemsPerDot(boardKeys(locations.data))} />} />
          {locations.isError ? (
            <ErrorState what="your places" onRetry={() => locations.refetch()} />
          ) : !locations.data ? (
            <SkeletonRows />
          ) : locations.data.length === 0 ? (
            <EmptyState title="No places yet">
              Give an item an area, container or bin and it shows up here as a key you can press.
            </EmptyState>
          ) : (
            <StorageBoard locations={locations.data} maxAreas={5} maxKeys={10} />
          )}
        </Card>

        <div className="grid min-w-0 items-start gap-4 md:grid-cols-2 xl:grid-cols-1">
          <Card tone="green">
            <CardHeader
              title={isBorrower ? 'borrowed' : 'checked out'}
              action={
                (out?.length ?? 0) > OUT_LIMIT && (
                  <Link to="/checked-out" className="link text-sm">
                    all {out?.length}
                  </Link>
                )
              }
            />
            {checkedOut.isError ? (
              <ErrorState what="checked-out items" onRetry={() => checkedOut.refetch()} />
            ) : !out ? (
              <SkeletonRows rows={2} />
            ) : out.length === 0 ? (
              <p className="px-5 py-4 text-sm text-muted">{isBorrower ? "You haven't borrowed anything." : 'Everything is where it belongs.'}</p>
            ) : (
              <ul className="divide-y">
                {out.slice(0, OUT_LIMIT).map(({ item, loan }) => (
                  <li key={loan.id} className="relative flex items-center gap-3 px-5 py-3 hover:bg-raised">
                    <div className="min-w-0 flex-1">
                      <Link to={itemLink(item.id)} className="line-clamp-2 break-words after:absolute after:inset-0">
                        {counted(loan, item.name)}
                      </Link>
                      <p className="break-words text-label text-muted">
                        {!isBorrower && loan.borrower_name && `${loan.borrower_name}, `}
                        {isOverdue(loan) ? (
                          <span className="text-danger">{dueLabel(loan)}</span>
                        ) : (
                          dueLabel(loan) ?? `taken ${formatAgo(loan.taken_at)}`
                        )}
                      </p>
                    </div>
                    <CheckInButton itemId={item.id} loan={loan} />
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card tone="green">
            <CardHeader
              title="recently added"
              action={
                <Link to="/items" className="link text-sm">
                  all items
                </Link>
              }
            />
            {recent.isError ? (
              <ErrorState what="recent items" onRetry={() => recent.refetch()} />
            ) : !recent.data ? (
              <SkeletonRows />
            ) : (
              <ul className="divide-y">
                {recent.data.items.map((item) => (
                  <li key={item.id} className="relative flex items-center gap-3 px-5 py-3 hover:bg-raised">
                    <ItemThumb item={item} />
                    <div className="min-w-0 flex-1">
                      <Link to={itemLink(item.id)} className="line-clamp-1 break-words after:absolute after:inset-0">
                        {item.name}
                      </Link>
                      <p className="line-clamp-1 text-label">
                        {item.checked_out_at ? (
                          <span className="text-green-ink">checked out</span>
                        ) : (
                          <PlacePath place={item.location} />
                        )}
                      </p>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          {topTags.length > 0 && (
            <Card>
              <CardHeader
                title="tags"
                action={
                  <Link to="/tags" className="link text-sm">
                    all tags
                  </Link>
                }
              />
              <div className="flex flex-wrap gap-2 px-5 py-4">
                {topTags.map((tag) => (
                  <TagBadge key={tag.id} tag={tag.name} count={tag.item_count} />
                ))}
              </div>
            </Card>
          )}
        </div>
      </div>
    </>
  );
};

export default DashboardPage;
