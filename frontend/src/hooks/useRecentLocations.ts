import { useQuery } from 'react-query';
import { itemsAPI } from '../api/api';

// Hook for fetching the current user's 5 most recently used area/container/bin
// combos, for pre-filling the New Item form's location suggestions.
export const useRecentLocations = (enabled = true) => {
  return useQuery('recent-locations', () => itemsAPI.getRecentLocations(), { enabled });
};
