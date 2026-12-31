import { useMutation, useQuery, useQueryClient } from 'react-query';
import { trainingsAPI } from '../api/api';

// Always asked again: who's trained also changes when someone leaves.
export const useTrainings = (enabled = true) =>
  useQuery('trainings', trainingsAPI.list, { staleTime: 0, enabled });

// Any change to a training, which can also show on items.
export const useTrainingChange = <T, V>(change: (input: V) => Promise<T>) => {
  const queryClient = useQueryClient();
  return useMutation<T, any, V>(change, {
    onSuccess: () => {
      for (const key of ['trainings', 'item', 'items']) queryClient.invalidateQueries(key);
    },
  });
};
