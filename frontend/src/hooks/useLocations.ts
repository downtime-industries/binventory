import { useQuery } from 'react-query';
import { locationsAPI, LocationsQuery } from '../api/api';

// Every area, container and bin in one flat list (linked by parent_id), or
// just the ones matching `params`.
export const useLocations = (params: LocationsQuery = {}, enabled = true) => {
  return useQuery(['locations', params], () => locationsAPI.getLocations(params), { enabled });
};
