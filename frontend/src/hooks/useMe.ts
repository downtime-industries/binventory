import { useQuery } from 'react-query';
import { authAPI } from '../api/api';

// Signing in and out both reload the page, so this can't outlive its session.
export const useMe = () => useQuery('me', authAPI.getMe, { staleTime: Infinity });
