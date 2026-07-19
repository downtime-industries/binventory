import { useQuery } from 'react-query';
import { locationsAPI } from '../api/api';

// Fetches a single area/container/bin by id, regardless of its type.
export const useLocationById = (id?: number) => {
  return useQuery(['location', id], () => locationsAPI.getLocation(id as number), {
    enabled: !!id,
  });
};
