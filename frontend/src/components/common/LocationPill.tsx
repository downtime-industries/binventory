import { Link } from 'react-router-dom';
import type { LocationRef } from '../../types';

interface LocationPillProps {
  location: LocationRef;
}

const URL_PREFIX: Record<LocationRef['type'], string> = {
  area: '/areas',
  container: '/containers',
  bin: '/bins',
};

const PILL_CLASS: Record<LocationRef['type'], string> = {
  area: 'bg-blue-100 text-blue-800 dark:bg-blue-900 dark:text-blue-200',
  container: 'bg-green-100 text-green-800 dark:bg-green-900 dark:text-green-200',
  bin: 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900 dark:text-yellow-200',
};

const LocationPill = ({ location }: LocationPillProps) => {
  return (
    <Link
      to={`${URL_PREFIX[location.type]}/${location.id}`}
      className={`pill ${PILL_CLASS[location.type]} hover:opacity-90 transition-opacity`}
      onClick={(e) => e.stopPropagation()} // Stop event propagation to parent
    >
      <span className="capitalize">{location.type}:</span> {location.name}
    </Link>
  );
};

export default LocationPill;
