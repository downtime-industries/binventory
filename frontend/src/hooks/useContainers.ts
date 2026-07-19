import { useQuery } from 'react-query';
import { locationsAPI } from '../api/api';

// Hook for fetching containers, optionally scoped to a parent area
export const useContainers = (params: { area_id?: number } = {}) => {
  return useQuery(['containers', params], () =>
    locationsAPI.getLocations({ type: 'container', parent_id: params.area_id })
  );
};
