import { Link } from 'react-router-dom';
import { tagPath } from '../../lib/links';

const TagBadge = ({ tag, count }: { tag: string; count?: number }) => (
  <Link
    to={tagPath(tag)}
    className="relative z-10 inline-flex max-w-full items-center gap-1.5 rounded-sm border border-control px-2.5 py-0.5 text-label hover:border-blue-ink hover:text-blue-ink"
  >
    <span className="truncate">{tag}</span>
    {count !== undefined && <span className="text-muted">{count}</span>}
  </Link>
);

export default TagBadge;
