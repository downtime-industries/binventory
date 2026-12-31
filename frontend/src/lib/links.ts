import { useLocation } from 'react-router-dom';
import type { LocationBreadcrumb, LocationRef, LocationType } from '../types';

const LOCATION_PATH: Record<LocationType, string> = { area: '/areas', container: '/containers', bin: '/bins' };

export const locationPath = (location: Pick<LocationRef, 'id' | 'type'>) =>
  `${LOCATION_PATH[location.type]}/${location.id}`;

export const tagPath = (name: string) => `/tags/${encodeURIComponent(name)}`;

export const breadcrumbRefs = (crumb: LocationBreadcrumb | null | undefined): LocationRef[] =>
  crumb ? [crumb.area, crumb.container, crumb.bin].filter((ref): ref is LocationRef => !!ref) : [];

// The item panel and the new-item form both open over whatever page you're
// on, driven by a query parameter, so they are linkable and Back closes them.
export const useOverlayLinks = () => {
  const { pathname, search } = useLocation();

  const withParams = (changes: Record<string, string | null>) => {
    const params = new URLSearchParams(search);
    for (const key of ['item', 'new', 'area', 'container', 'bin']) params.delete(key);
    for (const [key, value] of Object.entries(changes)) if (value) params.set(key, value);
    const query = params.toString();
    return query ? `${pathname}?${query}` : pathname;
  };

  return {
    itemLink: (id: number) => withParams({ item: String(id) }),
    newItemLink: (place?: LocationBreadcrumb) =>
      withParams({
        new: '1',
        area: place?.area?.name ?? null,
        container: place?.container?.name ?? null,
        bin: place?.bin?.name ?? null,
      }),
    closeLink: () => withParams({}),
  };
};
