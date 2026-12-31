import { useParams } from 'react-router-dom';
import { PlusIcon } from '@heroicons/react/24/outline';
import ItemList from '../components/items/ItemList';
import StorageKey, { DotScale, itemsPerDot, KeyGrid } from '../components/locations/StorageKey';
import { ButtonLink, Card, CardHeader, EmptyState, ErrorState, PageHeader, Readouts, SkeletonRows } from '../components/ui';
import { useLocationById } from '../hooks/useLocationDetail';
import { useLocations } from '../hooks/useLocations';
import { useRole } from '../hooks/useRole';
import { formatNumber } from '../lib/format';
import { breadcrumbRefs, locationPath, useOverlayLinks } from '../lib/links';
import type { LocationType } from '../types';

const CHILD_NOUN: Record<LocationType, string | null> = { area: 'containers', container: 'bins', bin: null };

// One page for all three levels - an area, container and bin differ only in
// what (if anything) nests inside them.
const LocationPage = () => {
  const { id } = useParams<{ id: string }>();
  const locationId = Number(id) || undefined;
  const { data, isError, refetch } = useLocationById(locationId);
  // The detail response only previews the first few children.
  const { data: children } = useLocations({ parent_id: locationId }, !!locationId);
  const { newItemLink } = useOverlayLinks();
  const { isBorrower } = useRole();

  if (isError || !locationId) {
    return (
      <Card>
        <ErrorState what="this place" onRetry={() => refetch()} />
      </Card>
    );
  }

  const childNoun = data && CHILD_NOUN[data.type];
  const addHere = (variant: 'primary' | 'outline') => (
    <ButtonLink to={newItemLink(data?.breadcrumb)} variant={variant} icon={PlusIcon}>
      add item here
    </ButtonLink>
  );

  return (
    <>
      <PageHeader
        title={data?.name ?? '…'}
        crumbs={[
          { label: 'places', to: '/locations' },
          ...breadcrumbRefs(data?.breadcrumb)
            .filter((ref) => ref.id !== locationId)
            .map((ref) => ({ label: ref.name, to: locationPath(ref) })),
        ]}
        action={
          data &&
          !isBorrower && (
            <div className="flex flex-wrap gap-3">
              <ButtonLink to={`/labels?for=${data.id}`}>{data.children_total ? 'print QR labels' : 'print QR label'}</ButtonLink>
              {addHere('outline')}
            </div>
          )
        }
      />

      <Readouts
        tone="blue"
        readouts={[
          { label: 'items', value: data && formatNumber(data.item_count) },
          { label: 'units', value: data && formatNumber(data.total_quantity) },
          ...(childNoun ? [{ label: childNoun, value: formatNumber(data.children_total) }] : []),
        ]}
      />

      {childNoun && data.children_total > 0 && (
        <Card tone="blue" className="mt-4">
          <CardHeader title={childNoun} action={children && <DotScale perDot={itemsPerDot(children)} />} />
          {children ? (
            <div className="p-5">
              <KeyGrid>
                {children.map((child) => (
                  <StorageKey key={child.id} location={child} perDot={itemsPerDot(children)} />
                ))}
              </KeyGrid>
            </div>
          ) : (
            <SkeletonRows rows={2} />
          )}
        </Card>
      )}

      <h2 className="mb-3 mt-8 text-title font-light">items</h2>
      <ItemList
        items={data?.items}
        isError={false}
        onRetry={() => refetch()}
        empty={
          <EmptyState title="Nothing stored here" action={!isBorrower && addHere('primary')}>
            {isBorrower ? 'It may all be checked out.' : 'Items you put here will be listed with everything else about them.'}
          </EmptyState>
        }
      />
    </>
  );
};

export default LocationPage;
