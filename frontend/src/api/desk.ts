import axios from 'axios';
import type { DeskInfo, DeskItem, DeskPerson } from '../types';

// The tablet's own access, apart from anyone's account: a front desk has a
// token that can only lend and return.
const KEY = 'deskToken';
export const getDeskToken = () => localStorage.getItem(KEY);
export const forgetDeskToken = () => localStorage.removeItem(KEY);

// Turns this browser into the front desk. Nobody stays signed in on it, or
// whoever is standing there could use their account.
export const becomeDesk = (token: string) => {
  localStorage.setItem(KEY, token);
  localStorage.removeItem('token');
  localStorage.removeItem('workspaceId');
};

const desk = axios.create({ baseURL: `${import.meta.env.VITE_API_URL || '/api'}/desk` });
desk.interceptors.request.use((config) => {
  config.headers['Authorization'] = `Bearer ${getDeskToken()}`;
  return config;
});

export const deskAPI = {
  info: async (): Promise<DeskInfo> => (await desk.get('')).data,
  search: async (search: string): Promise<DeskItem[]> => (await desk.get('/items', { params: { search } })).data,
  item: async (id: number): Promise<DeskItem> => (await desk.get(`/items/${id}`)).data,
  people: async (): Promise<DeskPerson[]> => (await desk.get('/people')).data,
  addPerson: async (name: string): Promise<DeskPerson> => (await desk.post('/people', { name })).data,
  checkOut: async (id: number, person: string, quantity: number): Promise<DeskItem> =>
    (await desk.post(`/items/${id}/check-out`, { person, quantity })).data,
  checkIn: async (id: number, loanId: number, quantity: number): Promise<DeskItem> =>
    (await desk.post(`/items/${id}/check-in`, { loan_id: loanId, quantity })).data,
};
