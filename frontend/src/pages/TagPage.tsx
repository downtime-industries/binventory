import { Link, useParams } from 'react-router-dom';
import ItemList from '../components/items/ItemList';
import { Card, CardHeader, EmptyState, ErrorState, PageHeader, Readouts } from '../components/ui';
import { useTag } from '../hooks/useTags';
import { formatNumber } from '../lib/format';
import { locationPath } from '../lib/links';

const TagPage = () => {
  const { tag = '' } = useParams<{ tag: string }>();
  const { data, isError, refetch } = useTag(tag);
  const places = data && [...data.areas, ...data.containers, ...data.bins];

  if (isError) {
    return (
      <Card>
        <ErrorState what="this tag" onRetry={() => refetch()} />
      </Card>
    );
  }

  return (
    <>
      <PageHeader title={tag} crumbs={[{ label: 'tags', to: '/tags' }]} />
      <Readouts
        tone="green"
        readouts={[
          { label: 'items', value: data && formatNumber(data.item_count) },
          { label: 'units', value: data && formatNumber(data.total_quantity) },
        ]}
      />

      {places && places.length > 0 && (
        <Card tone="blue" className="mt-4">
          <CardHeader title="found in" />
          <ul className="flex flex-wrap gap-2 px-5 py-4">
            {places.map((place) => (
              <li key={place.id}>
                <Link
                  to={locationPath(place)}
                  className="inline-flex min-h-[32px] items-center gap-2 rounded border border-blue/60 px-3 text-sm hover:border-blue-ink"
                >
                  {place.name}
                  <span className="text-label text-muted">{place.type}</span>
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <h2 className="mb-3 mt-8 text-title font-light">items</h2>
      <ItemList
        items={data?.items}
        isError={false}
        onRetry={() => refetch()}
        empty={<EmptyState title="Nothing has this tag right now" />}
      />
    </>
  );
};

export default TagPage;
