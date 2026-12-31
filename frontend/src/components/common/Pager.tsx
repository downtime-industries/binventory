import { ChevronLeftIcon, ChevronRightIcon } from '@heroicons/react/24/outline';
import { formatNumber } from '../../lib/format';
import { IconButton } from '../ui';

export interface Pagination {
  page: number;
  perPage: number;
  total: number;
  onChange: (page: number) => void;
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

export default Pager;
