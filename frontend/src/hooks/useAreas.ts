import { useQuery } from 'react-query';
import { locationsAPI } from '../api/api';

// Hook for fetching all areas
export const useAreas = () => {
  return useQuery('areas', () => locationsAPI.getLocations({ type: 'area' }));
};
