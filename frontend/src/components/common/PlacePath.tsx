import { Link } from 'react-router-dom';
import { breadcrumbRefs, locationPath } from '../../lib/links';
import type { LocationBreadcrumb } from '../../types';

// "garage / shelf a / bin 2", each level linked. Blue because it's a place.
const PlacePath = ({ place }: { place: LocationBreadcrumb | null | undefined }) => {
  const refs = breadcrumbRefs(place);
  if (refs.length === 0) return <span className="text-muted">no place yet</span>;

  return (
    <span className="break-words">
      {refs.map((ref, index) => (
        <span key={ref.id}>
          {index > 0 && <span className="text-muted"> / </span>}
          <Link
            to={locationPath(ref)}
            title={`${ref.type}: ${ref.name}`}
            className="relative z-10 text-blue-ink hover:underline hover:underline-offset-4"
          >
            {ref.name}
          </Link>
        </span>
      ))}
    </span>
  );
};

export default PlacePath;
