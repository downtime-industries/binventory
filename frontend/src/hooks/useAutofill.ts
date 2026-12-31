import { useMutation, useQuery, useQueryClient } from 'react-query';
import { autofillAPI } from '../api/api';
import type { AutofillResult } from '../types';

export const useAutofillStatus = (enabled = true) => useQuery('autofill', autofillAPI.getStatus, { enabled });

export const useAutofill = () => {
  const queryClient = useQueryClient();
  return useMutation<AutofillResult, any, string>(autofillAPI.fromLink, {
    onSettled: () => queryClient.invalidateQueries('autofill'),
  });
};
