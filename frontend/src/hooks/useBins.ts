import { useQuery } from 'react-query';
import { locationsAPI } from '../api/api';

// Hook for fetching bins, optionally scoped to a parent container
export const useBins = (params: { container_id?: number } = {}) => {
  return useQuery(['bins', params], () =>
    locationsAPI.getLocations({ type: 'bin', parent_id: params.container_id })
  );
};
