import { Link } from 'react-router-dom';
import { plural } from '../../lib/format';
import { locationPath } from '../../lib/links';
import type { LocationSummary } from '../../types';
import StorageKey, { itemsPerDot, KeyGrid } from './StorageKey';

interface StorageBoardProps {
  locations: LocationSummary[];
  maxAreas?: number;
  maxKeys?: number; // per area
}

// The places that get a key, for working out the board's shared dot scale.
export const boardKeys = (locations: LocationSummary[]) =>
  locations.filter((l) => l.type === 'container' || (l.type === 'bin' && l.parent_id === null));

// Like the group keys on a sampler: the area's initial, with its colour behind.
const AreaTile = ({ name }: { name: string }) => (
  <span
    aria-hidden
    className="mb-1 mr-1 flex h-8 w-8 flex-none items-center justify-center rounded-[1px] bg-ink text-title text-bg shadow-[4px_4px_0_rgb(var(--blue))]"
  >
    {Array.from(name)[0]}
  </span>
);

// Every area as a channel strip, with one key per container.
const StorageBoard = ({ locations, maxAreas = Infinity, maxKeys = Infinity }: StorageBoardProps) => {
  const areas = locations.filter((l) => l.type === 'area');
  const containers = locations.filter((l) => l.type === 'container');
  const orphans = locations.filter((l) => l.type !== 'area' && l.parent_id === null);
  const perDot = itemsPerDot(boardKeys(locations));

  // The fullest containers win when there isn't room for all of them.
  const keysFor = (candidates: LocationSummary[]) => {
    if (candidates.length <= maxKeys) return candidates;
    const kept = new Set([...candidates].sort((a, b) => b.item_count - a.item_count).slice(0, maxKeys));
    return candidates.filter((l) => kept.has(l));
  };

  const shownAreas = areas.slice(0, maxAreas);
  const hiddenAreas = areas.length - shownAreas.length;

  return (
    <div className="divide-y">
      {shownAreas.map((area) => {
        const inside = containers.filter((c) => c.parent_id === area.id);
        const shown = keysFor(inside);
        const loose = area.item_count - inside.reduce((sum, c) => sum + c.item_count, 0);
        return (
          <div key={area.id} className="grid gap-x-5 gap-y-4 px-5 py-5 lg:grid-cols-[132px_minmax(0,1fr)]">
            <div className="flex min-w-0 items-start gap-3 lg:flex-col">
              <AreaTile name={area.name} />
              <div className="min-w-0">
                <h3 className="break-words text-title font-light">
                  <Link to={locationPath(area)} className="hover:text-blue-ink">
                    {area.name}
                  </Link>
                </h3>
                <p className="text-label text-muted">
                  {plural(area.item_count, 'item')}
                  {inside.length > 0 && loose > 0 && `, ${loose} loose`}
                </p>
              </div>
            </div>
            <div className="min-w-0">
              {shown.length > 0 && (
                <KeyGrid>
                  {shown.map((container) => (
                    <StorageKey key={container.id} location={container} perDot={perDot} />
                  ))}
                </KeyGrid>
              )}
              {inside.length > shown.length && (
                <Link to={locationPath(area)} className="link mt-3 inline-block text-sm">
                  {inside.length - shown.length} more in {area.name}
                </Link>
              )}
            </div>
          </div>
        );
      })}

      {orphans.length > 0 && (
        <div className="px-5 py-4">
          <h3 className="mb-3 text-title font-light text-muted">not in an area</h3>
          <KeyGrid>
            {keysFor(orphans).map((location) => (
              <StorageKey key={location.id} location={location} perDot={perDot} />
            ))}
          </KeyGrid>
        </div>
      )}

      {hiddenAreas > 0 && (
        <div className="px-5 py-4">
          <Link to="/locations" className="link text-sm">
            {plural(hiddenAreas, 'more area')}
          </Link>
        </div>
      )}
    </div>
  );
};

export default StorageBoard;
