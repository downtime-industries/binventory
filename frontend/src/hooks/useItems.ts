import { useQuery, useMutation, useQueryClient, QueryClient } from 'react-query';
import { attachmentsAPI, itemsAPI, ItemsQuery } from '../api/api';
import type { ItemCheckIn, ItemCheckOut, ItemInput } from '../types';

// Any change to an item can move counts on places, tags and the dashboard
// (and saving one can create new places and tags), so every inventory
// mutation refreshes all of them rather than guessing which ones apply.
const INVENTORY_KEYS = [
  'items',
  'item',
  'stats',
  'checked-out-items',
  'loans',
  'recent-locations',
  'locations',
  'location',
  'areas',
  'containers',
  'bins',
  'tags',
  'tag',
  'searchAutocomplete',
];

const refreshInventory = (queryClient: QueryClient) => {
  for (const key of INVENTORY_KEYS) queryClient.invalidateQueries(key);
};

const useInventoryMutation = <TData, TVariables>(mutate: (variables: TVariables) => Promise<TData>) => {
  const queryClient = useQueryClient();
  return useMutation<TData, any, TVariables>(mutate, { onSuccess: () => refreshInventory(queryClient) });
};

// Hook for fetching items with filtering and pagination
export const useItems = (params: ItemsQuery = {}) => {
  return useQuery(['items', params], () => itemsAPI.getItems(params), {
    keepPreviousData: true,
    // Coming back to the tab isn't another search.
    refetchOnWindowFocus: !params.search,
  });
};

// Hook for fetching a single item by ID
export const useItem = (id: number) => {
  return useQuery(['item', id], () => itemsAPI.getItem(id), {
    enabled: !!id,
  });
};

// Hook for fetching workspace-wide totals
export const useStats = () => {
  return useQuery('stats', itemsAPI.getStats);
};

// Hook for fetching every currently checked-out item
export const useCheckedOutItems = () => {
  return useQuery('checked-out-items', () => itemsAPI.getCheckedOutItems());
};

export const useCreateItem = () => useInventoryMutation((data: ItemInput) => itemsAPI.createItem(data));

export const useUpdateItem = () =>
  useInventoryMutation(({ id, data }: { id: number; data: Partial<ItemInput> }) => itemsAPI.updateItem(id, data));

// Not useInventoryMutation: refetching ['item', id] for the item just
// deleted would 404 while its panel is still open.
export const useDeleteItem = () => {
  const queryClient = useQueryClient();
  return useMutation<{ message: string }, any, number>(itemsAPI.deleteItem, {
    onSuccess: (_, id) => {
      queryClient.cancelQueries(['item', id]);
      for (const key of INVENTORY_KEYS) if (key !== 'item') queryClient.invalidateQueries(key);
    },
  });
};

// Unassigns an item from its place because it's being taken to use
export const useCheckOutItem = () =>
  useInventoryMutation(({ id, data }: { id: number; data?: ItemCheckOut }) => itemsAPI.checkOutItem(id, data));

// Returns an item to storage
export const useCheckInItem = () =>
  useInventoryMutation(({ id, data }: { id: number; data?: ItemCheckIn }) => itemsAPI.checkInItem(id, data));

export const useUploadItemPhoto = () =>
  useInventoryMutation(({ id, file }: { id: number; file: File }) => attachmentsAPI.uploadForItem(id, file));

export const useRemovePhoto = () => useInventoryMutation((id: number) => attachmentsAPI.remove(id));
