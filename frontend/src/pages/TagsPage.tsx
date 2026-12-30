import { Link } from 'react-router-dom';
import { Card, EmptyState, ErrorState, PageHeader, SkeletonRows } from '../components/ui';
import { useTags } from '../hooks/useTags';
import { plural } from '../lib/format';
import { tagPath } from '../lib/links';

const TagsPage = () => {
  const { data, isError, refetch } = useTags();

  return (
    <>
      <PageHeader title="tags" />
      <Card>
        {isError ? (
          <ErrorState what="tags" onRetry={() => refetch()} />
        ) : !data ? (
          <SkeletonRows />
        ) : data.length === 0 ? (
          <EmptyState title="No tags yet">
            Tags group things that live in different places, like cables or camping. Add them when you add or edit an item.
          </EmptyState>
        ) : (
          <ul className="grid gap-px overflow-hidden rounded-lg bg-line sm:grid-cols-2 xl:grid-cols-3">
            {data.map((tag) => (
              <li key={tag.id} className="min-w-0 bg-surface">
                <Link
                  to={tagPath(tag.name)}
                  className="flex min-h-[52px] items-center justify-between gap-4 px-5 py-3 hover:bg-raised"
                >
                  <span className="truncate">{tag.name}</span>
                  <span className="whitespace-nowrap text-sm text-muted">{plural(tag.item_count, 'item')}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
};

export default TagsPage;
