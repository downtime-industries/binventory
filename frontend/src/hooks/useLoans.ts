import { useMutation, useQuery, useQueryClient } from 'react-query';
import { lendingAPI, LoansQuery } from '../api/api';

export const useLoans = (params: LoansQuery, enabled = true) =>
  useQuery(['loans', params], () => lendingAPI.listLoans(params), { keepPreviousData: true, enabled });

export const useLoanDays = () => useQuery('loan-days', lendingAPI.getLoanDays);

export const useSetLoanDays = () => {
  const queryClient = useQueryClient();
  return useMutation<number | null, any, number | null>(lendingAPI.setLoanDays, {
    onSuccess: (days) => {
      queryClient.setQueryData('loan-days', days);
    },
  });
};

export const useChangeDueDate = () => {
  const queryClient = useQueryClient();
  return useMutation<unknown, any, { id: number; dueOn: string | null }>(
    ({ id, dueOn }) => lendingAPI.changeDueDate(id, dueOn),
    {
      onSuccess: () => {
        for (const key of ['item', 'items', 'checked-out-items', 'loans']) queryClient.invalidateQueries(key);
      },
    }
  );
};
