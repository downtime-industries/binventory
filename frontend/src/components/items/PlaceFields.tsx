import { useAreas } from '../../hooks/useAreas';
import { useBins } from '../../hooks/useBins';
import { useContainers } from '../../hooks/useContainers';
import { useRecentLocations } from '../../hooks/useRecentLocations';
import AutocompleteInput from '../common/AutocompleteInput';

export interface PlaceNames {
  area: string;
  container: string;
  bin: string;
}

interface PlaceFieldsProps {
  idPrefix: string;
  value: PlaceNames;
  onChange: (value: PlaceNames) => void;
  suggestRecent?: boolean;
  nextFieldId?: string;
}

// Recently used names come first, then the rest alphabetically.
const recentFirst = (recent: (string | undefined)[], rest: string[]) => [
  ...new Set([...recent.filter((name): name is string => !!name), ...rest]),
];

// The area / container / bin trio. Picking a level clears the ones beneath
// it, since those belonged to the previous choice.
const PlaceFields = ({ idPrefix, value, onChange, suggestRecent = false, nextFieldId }: PlaceFieldsProps) => {
  const { data: areas = [] } = useAreas();
  const selectedArea = areas.find((a) => a.name === value.area);
  // -1 is not a real location id, so until an area is picked this scopes
  // the query to zero results instead of falling back to "all containers".
  const { data: containers = [] } = useContainers({ area_id: selectedArea?.id ?? -1 });
  const selectedContainer = containers.find((c) => c.name === value.container);
  const { data: bins = [] } = useBins({ container_id: selectedContainer?.id ?? -1 });
  const { data: recentData } = useRecentLocations(suggestRecent);
  const recent = (suggestRecent && recentData) || [];

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
      <AutocompleteInput
        id={`${idPrefix}-area`}
        name="area"
        label="area"
        value={value.area}
        onChange={(e) => onChange({ ...value, area: e.target.value })}
        onSelect={(area) => onChange({ area, container: '', bin: '' })}
        suggestions={recentFirst(recent.map((l) => l.area?.name), areas.map((a) => a.name))}
        placeholder="Garage"
        nextFieldId={`${idPrefix}-container`}
      />
      <AutocompleteInput
        id={`${idPrefix}-container`}
        name="container"
        label="container"
        value={value.container}
        onChange={(e) => onChange({ ...value, container: e.target.value })}
        onSelect={(container) => onChange({ ...value, container, bin: '' })}
        suggestions={recentFirst(recent.map((l) => l.container?.name), containers.map((c) => c.name))}
        placeholder="Shelf A"
        nextFieldId={`${idPrefix}-bin`}
      />
      <AutocompleteInput
        id={`${idPrefix}-bin`}
        name="bin"
        label="bin"
        value={value.bin}
        onChange={(e) => onChange({ ...value, bin: e.target.value })}
        onSelect={(bin) => onChange({ ...value, bin })}
        suggestions={recentFirst(recent.map((l) => l.bin?.name), bins.map((b) => b.name))}
        placeholder="Bin 2"
        nextFieldId={nextFieldId}
      />
    </div>
  );
};

export default PlaceFields;
