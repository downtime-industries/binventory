import { useQuery } from 'react-query';
import { authAPI } from '../api/api';

// Signing in and out both reload the page, so this can't outlive its session.
// Without one it doesn't ask: the 401 would send a public page to sign-in.
export const useMe = () =>
  useQuery('me', authAPI.getMe, { staleTime: Infinity, enabled: !!localStorage.getItem('token') });
