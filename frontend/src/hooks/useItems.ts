import { useQuery, useMutation, useQueryClient } from 'react-query';
import { itemsAPI, ItemsQuery } from '../api/api';
import type { ItemCheckIn, ItemInput } from '../types';

// Hook for fetching items with filtering and pagination
export const useItems = (params: ItemsQuery = {}) => {
  return useQuery(['items', params], () => itemsAPI.getItems(params), {
    keepPreviousData: true,
  });
};

// Hook for fetching a single item by ID
export const useItem = (id: number) => {
  return useQuery(['item', id], () => itemsAPI.getItem(id), {
    enabled: !!id,
  });
};

// Hook for creating a new item
export const useCreateItem = () => {
  const queryClient = useQueryClient();

  return useMutation((data: ItemInput) => itemsAPI.createItem(data), {
    onSuccess: () => {
      queryClient.invalidateQueries('items');
      queryClient.invalidateQueries('recent-locations');
    },
  });
};

// Hook for updating an item
export const useUpdateItem = () => {
  const queryClient = useQueryClient();

  return useMutation(
    ({ id, data }: { id: number; data: Partial<ItemInput> }) => itemsAPI.updateItem(id, data),
    {
      onSuccess: (_, variables) => {
        queryClient.invalidateQueries('items');
        queryClient.invalidateQueries(['item', variables.id]);
      },
    }
  );
};

// Hook for deleting an item
export const useDeleteItem = () => {
  const queryClient = useQueryClient();

  return useMutation(itemsAPI.deleteItem, {
    onSuccess: () => {
      queryClient.invalidateQueries('items');
    },
  });
};

// Hook for fetching every currently checked-out item
export const useCheckedOutItems = () => {
  return useQuery('checked-out-items', () => itemsAPI.getCheckedOutItems());
};

// Hook for checking an item out (unassigning it from its bin to use it)
export const useCheckOutItem = () => {
  const queryClient = useQueryClient();

  return useMutation((id: number) => itemsAPI.checkOutItem(id), {
    onSuccess: (_, id) => {
      queryClient.invalidateQueries('items');
      queryClient.invalidateQueries(['item', id]);
      queryClient.invalidateQueries('checked-out-items');
    },
  });
};

// Hook for checking an item back in (returning it to storage)
export const useCheckInItem = () => {
  const queryClient = useQueryClient();

  return useMutation(
    ({ id, data }: { id: number; data?: ItemCheckIn }) => itemsAPI.checkInItem(id, data),
    {
      onSuccess: (_, variables) => {
        queryClient.invalidateQueries('items');
        queryClient.invalidateQueries(['item', variables.id]);
        queryClient.invalidateQueries('checked-out-items');
        queryClient.invalidateQueries('recent-locations');
      },
    }
  );
};
