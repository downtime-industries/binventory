import StorageBoard, { boardKeys } from '../components/locations/StorageBoard';
import { DotScale, itemsPerDot } from '../components/locations/StorageKey';
import { ButtonLink, Card, CardHeader, EmptyState, ErrorState, PageHeader, Readouts, SkeletonRows } from '../components/ui';
import { useLocations } from '../hooks/useLocations';
import { useRole } from '../hooks/useRole';
import { formatNumber } from '../lib/format';
import type { LocationType } from '../types';

const PlacesPage = () => {
  const { data, isError, refetch } = useLocations();
  const { isBorrower } = useRole();
  const count = (type: LocationType) => data && formatNumber(data.filter((l) => l.type === type).length);

  return (
    <>
      <PageHeader
        title="places"
        action={!!data?.length && !isBorrower && <ButtonLink to="/labels">print QR labels</ButtonLink>}
      />
      <Readouts
        tone="blue"
        readouts={[
          { label: 'areas', value: count('area') },
          { label: 'containers', value: count('container') },
          { label: 'bins', value: count('bin') },
        ]}
      />
      <Card tone="blue" className="mt-4">
        <CardHeader title="containers" action={data && <DotScale perDot={itemsPerDot(boardKeys(data))} />} />
        {isError ? (
          <ErrorState what="your places" onRetry={() => refetch()} />
        ) : !data ? (
          <SkeletonRows />
        ) : data.length === 0 ? (
          <EmptyState title="No places yet">
            Places appear when you use them. Give an item an area, container or bin and it shows up here.
          </EmptyState>
        ) : (
          <StorageBoard locations={data} />
        )}
      </Card>
    </>
  );
};

export default PlacesPage;
