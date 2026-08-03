import { useState } from 'react';
import { useCheckInItem } from '../../hooks/useItems';
import { useAreas } from '../../hooks/useAreas';
import { useContainers } from '../../hooks/useContainers';
import { useBins } from '../../hooks/useBins';
import AutocompleteInput from '../common/AutocompleteInput';
import LocationPill from '../common/LocationPill';
import type { Item } from '../../types';

interface CheckInPanelProps {
  item: Item;
  onDone?: () => void;
}

// Shown for a checked-out item - "Check In" alone puts it back exactly
// where checked_out_from says it came from (an empty check-in request), or
// "Check in elsewhere" reveals a location form pre-filled with that same
// origin so only the level(s) actually being changed need editing.
const CheckInPanel = ({ item, onDone }: CheckInPanelProps) => {
  const [showOverride, setShowOverride] = useState(false);
  const origin = item.checked_out_from;
  const [formData, setFormData] = useState({
    area: origin?.area?.name || '',
    container: origin?.container?.name || '',
    bin: origin?.bin?.name || '',
  });

  const checkInMutation = useCheckInItem();

  const { data: areas = [] } = useAreas();
  const selectedArea = areas.find((a) => a.name === formData.area);
  const { data: containers = [] } = useContainers({ area_id: selectedArea?.id ?? -1 });
  const selectedContainer = containers.find((c) => c.name === formData.container);
  const { data: bins = [] } = useBins({ container_id: selectedContainer?.id ?? -1 });

  const handleReturnToOrigin = async () => {
    try {
      await checkInMutation.mutateAsync({ id: item.id });
      onDone?.();
    } catch (err) {
      console.error('Failed to check in item:', err);
      alert('Failed to check in item. Please try again.');
    }
  };

  const handleCheckInElsewhere = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await checkInMutation.mutateAsync({ id: item.id, data: formData });
      onDone?.();
    } catch (err) {
      console.error('Failed to check in item:', err);
      alert('Failed to check in item. Please try again.');
    }
  };

  const hasOrigin = origin?.area || origin?.container || origin?.bin;

  return (
    <div className="rounded-lg border border-orange-200 dark:border-orange-900 bg-orange-50 dark:bg-orange-900/20 p-4">
      <p className="text-sm font-medium text-orange-800 dark:text-orange-200">Checked out</p>
      {item.checked_out_at && (
        <p className="text-xs text-orange-700 dark:text-orange-300">
          Since {new Date(item.checked_out_at).toLocaleString()}
        </p>
      )}

      {hasOrigin && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <span className="text-xs text-orange-700 dark:text-orange-300">Came from:</span>
          {origin?.area && <LocationPill location={origin.area} />}
          {origin?.container && <LocationPill location={origin.container} />}
          {origin?.bin && <LocationPill location={origin.bin} />}
        </div>
      )}

      <div className="mt-3 flex flex-wrap gap-2">
        <button
          type="button"
          onClick={handleReturnToOrigin}
          disabled={checkInMutation.isLoading}
          className="btn btn-primary"
        >
          {checkInMutation.isLoading ? 'Checking in...' : 'Check In'}
        </button>
        <button type="button" onClick={() => setShowOverride((v) => !v)} className="btn btn-secondary">
          {showOverride ? 'Cancel' : 'Check in elsewhere'}
        </button>
      </div>

      {showOverride && (
        <form onSubmit={handleCheckInElsewhere} className="mt-4 space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <AutocompleteInput
              id="checkin-area"
              name="area"
              label="Area"
              value={formData.area}
              onChange={(e) => setFormData((prev) => ({ ...prev, area: e.target.value }))}
              onSelect={(value) => setFormData((prev) => ({ ...prev, area: value, container: '', bin: '' }))}
              suggestions={areas.map((a) => a.name)}
              placeholder="Select or enter area"
              nextFieldId="checkin-container"
            />
            <AutocompleteInput
              id="checkin-container"
              name="container"
              label="Container"
              value={formData.container}
              onChange={(e) => setFormData((prev) => ({ ...prev, container: e.target.value }))}
              onSelect={(value) => setFormData((prev) => ({ ...prev, container: value, bin: '' }))}
              suggestions={containers.map((c) => c.name)}
              placeholder="Select or enter container"
              nextFieldId="checkin-bin"
            />
            <AutocompleteInput
              id="checkin-bin"
              name="bin"
              label="Bin"
              value={formData.bin}
              onChange={(e) => setFormData((prev) => ({ ...prev, bin: e.target.value }))}
              onSelect={(value) => setFormData((prev) => ({ ...prev, bin: value }))}
              suggestions={bins.map((b) => b.name)}
              placeholder="Select or enter bin"
            />
          </div>
          <button type="submit" disabled={checkInMutation.isLoading} className="btn btn-primary">
            {checkInMutation.isLoading ? 'Checking in...' : 'Confirm check-in'}
          </button>
        </form>
      )}
    </div>
  );
};

export default CheckInPanel;
