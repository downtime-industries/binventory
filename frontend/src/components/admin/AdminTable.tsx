import { ReactNode, useEffect, useState } from 'react';
import { useQuery } from 'react-query';
import type { AdminListQuery } from '../../api/api';
import { cx } from '../../lib/cx';
import { formatNumber } from '../../lib/format';
import Pager from '../common/Pager';
import { Card, CardHeader, EmptyState, ErrorState, SkeletonRows } from '../ui';

const PER_PAGE = 10;

export interface Column<Row> {
  label: string;
  right?: boolean;
  wide?: boolean; // takes two of the three tracks on a phone
  cell: (row: Row) => ReactNode;
}

interface AdminTableProps<Row> {
  title: string;
  searchLabel: string;
  template: string; // lg:grid-cols-[...], one track per column
  columns: Column<Row>[]; // the first one names the row
  load: (query: AdminListQuery) => Promise<{ rows: Row[]; total: number }>;
}

// Rows line up in columns when there's room, and become labelled blocks when
// there isn't. Every cell keeps its label for screen readers either way.
function AdminTable<Row extends { id: number }>({ title, searchLabel, template, columns, load }: AdminTableProps<Row>) {
  const [text, setText] = useState('');
  const [query, setQuery] = useState({ search: '', page: 1 });

  useEffect(() => {
    const search = text.trim();
    const timeout = setTimeout(() => setQuery((q) => (q.search === search ? q : { search, page: 1 })), 250);
    return () => clearTimeout(timeout);
  }, [text]);

  const { data, isError, isPreviousData, refetch } = useQuery(
    ['admin', title, query],
    () => load({ search: query.search || undefined, skip: (query.page - 1) * PER_PAGE, limit: PER_PAGE }),
    { keepPreviousData: true }
  );

  return (
    <Card>
      <CardHeader
        title={title}
        action={data && <span className="text-sm text-muted">{formatNumber(data.total)}</span>}
      />
      <div className="border-b p-3">
        <input
          type="search"
          aria-label={searchLabel}
          placeholder={searchLabel}
          value={text}
          onChange={(e) => setText(e.target.value)}
          className="input lg:max-w-sm"
        />
      </div>
      {isError ? (
        <ErrorState what={title} onRetry={() => refetch()} />
      ) : !data ? (
        <SkeletonRows />
      ) : data.rows.length === 0 ? (
        <EmptyState title={query.search ? 'Nothing matches' : `No ${title} yet`} />
      ) : (
        <div className={cx(isPreviousData && 'opacity-50')}>
          <div aria-hidden className={cx('hidden gap-x-5 border-b px-5 py-2.5 text-label text-muted lg:grid', template)}>
            {columns.map(({ label, right }) => (
              <span key={label} className={cx(right && 'text-right')}>
                {label}
              </span>
            ))}
          </div>
          <ul className="divide-y">
            {data.rows.map((row) => (
              <li key={row.id} className={cx('grid grid-cols-3 items-start gap-x-4 gap-y-2 px-5 py-3 text-sm lg:items-baseline lg:gap-x-5', template)}>
                {columns.map(({ label, right, wide, cell }, i) => (
                  <div
                    key={label}
                    className={cx(
                      'min-w-0 break-words lg:col-span-1',
                      i === 0 && 'col-span-3',
                      wide && 'col-span-2',
                      right && 'lg:text-right'
                    )}
                  >
                    <span className={cx('text-label text-muted lg:sr-only', i === 0 ? 'sr-only' : 'block')}>{label}</span>
                    {cell(row)}
                  </div>
                ))}
              </li>
            ))}
          </ul>
          <Pager
            page={query.page}
            perPage={PER_PAGE}
            total={data.total}
            onChange={(page) => setQuery((q) => ({ ...q, page }))}
          />
        </div>
      )}
    </Card>
  );
}

export default AdminTable;
