import axios from 'axios';
import type {
  AccountDeletionPreview,
  AdminOverview,
  AdminUser,
  AdminWorkspace,
  Attachment,
  AutocompleteResult,
  AutofillResult,
  AutofillStatus,
  ClaimPreview,
  ConnectedApp,
  ConnectRequest,
  InvitationPreview,
  InviteOut,
  InventoryStats,
  Item,
  ItemCheckIn,
  ItemCheckOut,
  ItemInput,
  ItemSort,
  LocationBreadcrumb,
  LocationDetail,
  LocationSummary,
  LocationType,
  LoanList,
  LoanStatus,
  MCPCredential,
  MCPCredentialCreated,
  MCPCredentialScope,
  Me,
  Member,
  MembershipRole,
  Membership,
  Person,
  Training,
  TrainingCandidate,
  SearchResult,
  TagDetail,
  TagWithCount,
  TwoFactorSetup,
  Desk,
  DeskCreated,
  JoinLink,
  LabelItem,
  LabelOptions,
  LabelSettings,
  LabelTarget,
  ReportOptions,
  ReportSummary,
  Webhook,
  WebhookEvent,
} from '../types';

const API_URL = import.meta.env.VITE_API_URL || '/api';

// Create an axios instance
const api = axios.create({
  baseURL: API_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Add a request interceptor to include the auth token and active workspace
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token');
    if (token) {
      config.headers['Authorization'] = `Bearer ${token}`;
    }
    const workspaceId = localStorage.getItem('workspaceId');
    if (workspaceId) {
      config.headers['X-Workspace-Id'] = workspaceId;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

// Add a response interceptor for error handling
api.interceptors.response.use(
  (response) => response,
  (error) => {
    // A 401 from the login/register attempt itself means "wrong
    // credentials", not "your session expired" - let it flow through to
    // the caller's own error handling instead of forcing a redirect that
    // wipes the error message before it's ever shown.
    const isAuthAttempt = error.config?.url?.includes('/auth/login') || error.config?.url?.includes('/auth/register');
    if (error.response && error.response.status === 401 && !isAuthAttempt) {
      localStorage.removeItem('token');
      localStorage.removeItem('workspaceId');
      window.location.href = '/login';
    }
    return Promise.reject(error);
  }
);

interface TokenResponse {
  access_token: string;
  token_type: string;
}

function storeToken(token: string) {
  localStorage.setItem('token', token);
  // A fresh login/registration should re-resolve the active workspace from
  // scratch rather than keep whatever the previous session had selected.
  localStorage.removeItem('workspaceId');
}

// Auth API
export const authAPI = {
  getMethods: async (): Promise<{ github: boolean }> => {
    const response = await api.get('/auth/methods');
    return response.data;
  },

  login: async () => {
    window.location.href = `${API_URL}/auth/login`;
  },

  loginWithPassword: async (email: string, password: string, code: string): Promise<void> => {
    const response = await api.post<TokenResponse>('/auth/login', { email, password, code });
    storeToken(response.data.access_token);
  },

  register: async (email: string, password: string): Promise<void> => {
    const response = await api.post<TokenResponse>('/auth/register', { email, password });
    storeToken(response.data.access_token);
  },

  logout: () => {
    localStorage.removeItem('token');
    localStorage.removeItem('workspaceId');
    window.location.href = '/';
  },

  handleCallback: async (token: string) => {
    storeToken(token);
  },

  getMe: async (): Promise<Me> => {
    const response = await api.get('/me');
    return response.data;
  },

  // These three sign out every session, so each answers with a new token for
  // this one.
  changePassword: async (password: string, newPassword: string): Promise<void> => {
    const response = await api.post<TokenResponse>('/me/password', { password, new_password: newPassword });
    localStorage.setItem('token', response.data.access_token);
  },

  turnOnTwoFactor: async (password: string, secret: string, code: string): Promise<string[]> => {
    const response = await api.post('/me/two-factor', { password, secret, code });
    localStorage.setItem('token', response.data.access_token);
    return response.data.recovery_codes;
  },

  turnOffTwoFactor: async (password: string, code: string): Promise<void> => {
    const response = await api.post<TokenResponse>('/me/two-factor/off', { password, code });
    localStorage.setItem('token', response.data.access_token);
  },

  setUpTwoFactor: async (password: string): Promise<TwoFactorSetup> => {
    const response = await api.post('/me/two-factor/setup', { password });
    return response.data;
  },

  previewDeletion: async (): Promise<AccountDeletionPreview> => {
    const response = await api.get('/me/deletion');
    return response.data;
  },

  deleteAccount: async (confirmation: { password: string } | { username: string }): Promise<void> => {
    await api.post('/me/delete', confirmation);
    localStorage.removeItem('token');
    localStorage.removeItem('workspaceId');
  },

  getBillingToken: async (): Promise<string> => {
    const response = await api.get<{ token: string }>('/auth/billing-token');
    return response.data.token;
  },
};

export interface ItemsQuery {
  search?: string;
  location_id?: number;
  tag?: string;
  unplaced?: boolean;
  sort?: ItemSort;
  skip?: number;
  limit?: number;
}

// Items API
export const itemsAPI = {
  getItems: async (params: ItemsQuery = {}): Promise<SearchResult> => {
    const response = await api.get('/items', { params });
    return response.data;
  },

  getStats: async (): Promise<InventoryStats> => {
    const response = await api.get('/stats');
    return response.data;
  },

  getItem: async (id: number): Promise<Item> => {
    const response = await api.get(`/items/${id}`);
    return response.data;
  },

  createItem: async (itemData: ItemInput): Promise<Item> => {
    const response = await api.post('/items', itemData);
    return response.data;
  },

  updateItem: async (id: number, itemData: Partial<ItemInput>): Promise<Item> => {
    const response = await api.put(`/items/${id}`, itemData);
    return response.data;
  },

  deleteItem: async (id: number): Promise<{ message: string }> => {
    const response = await api.delete(`/items/${id}`);
    return response.data;
  },

  searchAutocomplete: async (query: string): Promise<AutocompleteResult> => {
    const response = await api.get('/search/autocomplete', {
      params: { q: query },
    });
    return response.data;
  },

  // Which result was opened. Nobody waits for it, or needs to know if it fails.
  recordSearchClick: (searchId: string, itemId: number): void => {
    api.post('/search/clicks', { search_id: searchId, item_id: itemId }).catch(() => {});
  },

  getRecentLocations: async (): Promise<LocationBreadcrumb[]> => {
    const response = await api.get('/items/recent-locations');
    return response.data;
  },

  getCheckedOutItems: async (): Promise<Item[]> => {
    const response = await api.get('/items/checked-out');
    return response.data;
  },

  checkOutItem: async (id: number, data: ItemCheckOut = {}): Promise<Item> => {
    const response = await api.post(`/items/${id}/check-out`, data);
    return response.data;
  },

  checkInItem: async (id: number, data: ItemCheckIn = {}): Promise<Item> => {
    const response = await api.post(`/items/${id}/check-in`, data);
    return response.data;
  },
};

export interface LoansQuery {
  status?: LoanStatus;
  item_id?: number;
  skip?: number;
  limit?: number;
}

// Lending API - who has what, and for how long
export const lendingAPI = {
  listLoans: async (params: LoansQuery = {}): Promise<LoanList> => {
    const response = await api.get('/loans', { params });
    return response.data;
  },

  changeDueDate: async (loanId: number, dueOn: string | null): Promise<void> => {
    await api.patch(`/loans/${loanId}`, { due_on: dueOn });
  },

  getLoanDays: async (): Promise<number | null> => {
    const response = await api.get('/lending');
    return response.data.loan_days;
  },

  setLoanDays: async (days: number | null): Promise<number | null> => {
    const response = await api.put('/lending', { loan_days: days });
    return response.data.loan_days;
  },
};

// The one link anyone can use to become a borrower. Changing it is for owners.
export const joinLinkAPI = {
  get: async (): Promise<JoinLink> => {
    const response = await api.get('/join-link');
    return response.data;
  },

  renew: async (): Promise<JoinLink> => {
    const response = await api.post('/join-link');
    return response.data;
  },

  turnOff: async (): Promise<JoinLink> => {
    const response = await api.delete('/join-link');
    return response.data;
  },

  preview: async (token: string): Promise<{ workspace_name: string | null }> => {
    const response = await api.get(`/join/${encodeURIComponent(token)}`);
    return response.data;
  },

  // Signs them in too, and says which workspace they joined.
  join: async (token: string, data: { name: string; email?: string; password?: string }): Promise<number> => {
    const response = await api.post<TokenResponse & { workspace_id: number }>(`/join/${encodeURIComponent(token)}`, data);
    localStorage.setItem('token', response.data.access_token);
    return response.data.workspace_id;
  },
};

// Front desk tablets (workspace owner only). What a tablet itself uses is in
// desk.ts.
export const desksAPI = {
  list: async (): Promise<Desk[]> => {
    const response = await api.get('/desks');
    return response.data;
  },

  create: async (name: string): Promise<DeskCreated> => {
    const response = await api.post('/desks', { name });
    return response.data;
  },

  remove: async (id: number): Promise<void> => {
    await api.delete(`/desks/${id}`);
  },
};

// People who borrow without an account.
export const peopleAPI = {
  list: async (): Promise<Person[]> => {
    const response = await api.get('/people');
    return response.data;
  },

  add: async (name: string): Promise<Person> => {
    const response = await api.post('/people', { name });
    return response.data;
  },

  remove: async (id: number): Promise<void> => {
    await api.delete(`/people/${id}`);
  },
};

// Trainings some items need, and who has done them
export const trainingsAPI = {
  list: async (): Promise<Training[]> => (await api.get('/trainings')).data,

  people: async (): Promise<TrainingCandidate[]> => (await api.get('/trainings/people')).data,

  create: async (name: string): Promise<void> => {
    await api.post('/trainings', { name });
  },

  rename: async (id: number, name: string): Promise<void> => {
    await api.put(`/trainings/${id}`, { name });
  },

  remove: async (id: number): Promise<void> => {
    await api.delete(`/trainings/${id}`);
  },

  mark: async (id: number, key: string): Promise<void> => {
    await api.put(`/trainings/${id}/people/${key}`);
  },

  unmark: async (id: number, key: string): Promise<void> => {
    await api.delete(`/trainings/${id}/people/${key}`);
  },
};

// Webhooks API (workspace owner only)
export const webhooksAPI = {
  list: async (): Promise<Webhook[]> => {
    const response = await api.get('/webhooks');
    return response.data;
  },

  create: async (url: string, events: WebhookEvent[]): Promise<Webhook & { secret: string }> => {
    const response = await api.post('/webhooks', { url, events });
    return response.data;
  },

  test: async (id: number): Promise<{ ok: boolean; error: string | null }> => {
    const response = await api.post(`/webhooks/${id}/test`);
    return response.data;
  },

  remove: async (id: number): Promise<void> => {
    await api.delete(`/webhooks/${id}`);
  },
};

// Autofill API - reads a product link and suggests an item, without saving it
export const autofillAPI = {
  getStatus: async (): Promise<AutofillStatus> => {
    const response = await api.get('/autofill');
    return response.data;
  },

  fromLink: async (url: string): Promise<AutofillResult> => {
    const response = await api.post('/autofill', { url });
    return response.data;
  },
};

// Insurance report API
const postForPdf = async (path: string, options: object): Promise<Blob> => {
  try {
    const response = await api.post(path, options, { responseType: 'blob' });
    return response.data;
  } catch (err: any) {
    // The reason for a failure arrives as a blob too.
    if (err?.response?.data instanceof Blob) {
      err.response.data = await err.response.data.text().then(JSON.parse).catch(() => null);
    }
    throw err;
  }
};

export const reportAPI = {
  getSummary: async (): Promise<ReportSummary> => {
    const response = await api.get('/report');
    return response.data;
  },

  create: (options: ReportOptions) => postForPdf('/report', options),
};

export const labelsAPI = {
  getSettings: async (): Promise<LabelSettings> => {
    const response = await api.get('/labels');
    return response.data;
  },

  create: (options: LabelOptions) => postForPdf('/labels', options),

  open: async (locationId: number): Promise<LabelTarget> => {
    const response = await api.get(`/labels/${locationId}`);
    return response.data;
  },

  listItems: async (): Promise<LabelItem[]> => {
    const response = await api.get('/labels/items');
    return response.data;
  },

  openItem: async (itemId: number): Promise<{ id: number; workspace_id: number }> => {
    const response = await api.get(`/labels/items/${itemId}`);
    return response.data;
  },
};

export interface LocationsQuery {
  type?: LocationType;
  parent_id?: number;
  search?: string;
}

// Locations API - areas, containers, and bins are all "locations" that nest
// under one another (container under area, bin under container).
export const locationsAPI = {
  getLocations: async (params: LocationsQuery = {}): Promise<LocationSummary[]> => {
    const response = await api.get('/locations', { params });
    return response.data;
  },

  getLocation: async (id: number): Promise<LocationDetail> => {
    const response = await api.get(`/locations/${id}`);
    return response.data;
  },

  createLocation: async (data: {
    name: string;
    type: LocationType;
    parent_id?: number | null;
  }): Promise<LocationSummary> => {
    const response = await api.post('/locations', data);
    return response.data;
  },

  updateLocation: async (
    id: number,
    data: { name?: string; parent_id?: number | null }
  ): Promise<LocationSummary> => {
    const response = await api.patch(`/locations/${id}`, data);
    return response.data;
  },

  deleteLocation: async (id: number): Promise<{ message: string }> => {
    const response = await api.delete(`/locations/${id}`);
    return response.data;
  },
};

// Tags API
export const tagsAPI = {
  getTags: async (): Promise<TagWithCount[]> => {
    const response = await api.get('/tags');
    return response.data;
  },

  getTag: async (name: string): Promise<TagDetail> => {
    const response = await api.get(`/tags/${encodeURIComponent(name)}`);
    return response.data;
  },
};

// Workspaces API
export const workspacesAPI = {
  listMyWorkspaces: async (): Promise<Membership[]> => {
    const response = await api.get('/workspaces');
    return response.data;
  },

  switchTo: (workspaceId: number) => {
    localStorage.setItem('workspaceId', String(workspaceId));
  },
};

// Members API (current workspace, resolved via the X-Workspace-Id header)
export const membersAPI = {
  list: async (): Promise<Member[]> => {
    const response = await api.get('/members');
    return response.data;
  },

  update: async (userId: number, data: { name?: string; role?: MembershipRole }): Promise<Member> => {
    const response = await api.patch(`/members/${userId}`, data);
    return response.data;
  },

  remove: async (userId: number): Promise<{ message: string }> => {
    const response = await api.delete(`/members/${userId}`);
    return response.data;
  },
};

// Invitations API
export const invitationsAPI = {
  create: async (email: string, role: MembershipRole = 'member'): Promise<InviteOut> => {
    const response = await api.post('/invitations', { email, role });
    return response.data;
  },

  preview: async (token: string): Promise<InvitationPreview> => {
    const response = await api.get(`/invitations/${token}`);
    return response.data;
  },

  accept: async (token: string, name: string, password?: string): Promise<void> => {
    const response = await api.post<TokenResponse>(`/invitations/${token}/accept`, { name, password });
    storeToken(response.data.access_token);
  },
};

// Claims API - keeping an inventory an agent started without an account
export const claimsAPI = {
  preview: async (token: string): Promise<ClaimPreview> => {
    const response = await api.get(`/claims/${encodeURIComponent(token)}`);
    return response.data;
  },

  claim: async (token: string, keepAgentAccess: boolean): Promise<{ workspace_id: number }> => {
    const response = await api.post(`/claims/${encodeURIComponent(token)}`, { keep_agent_access: keepAgentAccess });
    return response.data;
  },
};

// Apps connected over OAuth, such as Claude or ChatGPT
export const connectedAppsAPI = {
  previewRequest: async (request: string): Promise<ConnectRequest> => {
    const response = await api.get('/connect', { params: { request } });
    return response.data;
  },

  approve: async (request: string, workspaceId: number, readOnly: boolean): Promise<string> => {
    const response = await api.post('/connect', { request, workspace_id: workspaceId, read_only: readOnly });
    return response.data.redirect_to;
  },

  list: async (): Promise<ConnectedApp[]> => {
    const response = await api.get('/connected-apps');
    return response.data;
  },

  disconnect: async (id: number): Promise<{ message: string }> => {
    const response = await api.delete(`/connected-apps/${id}`);
    return response.data;
  },
};

// Attachments API
export const attachmentsAPI = {
  uploadForItem: async (itemId: number, file: File): Promise<Attachment> => {
    const formData = new FormData();
    formData.append('file', file);
    const response = await api.post(`/items/${itemId}/attachments`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return response.data;
  },

  uploadForLocation: async (locationId: number, file: File): Promise<Attachment> => {
    const formData = new FormData();
    formData.append('file', file);
    const response = await api.post(`/locations/${locationId}/attachments`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return response.data;
  },

  remove: async (attachmentId: number): Promise<{ message: string }> => {
    const response = await api.delete(`/attachments/${attachmentId}`);
    return response.data;
  },

  // Attachment content is served from an authenticated endpoint (not a
  // plain public URL), so a bare <img src="..."> can't load it directly -
  // the browser won't attach our bearer token/workspace header to that
  // request. Fetch the bytes through the authenticated axios client
  // instead and hand back a blob: URL for <img> to use.
  fetchAsObjectUrl: async (relativeUrl: string): Promise<string> => {
    // These URLs already include /api, so leave it off the base.
    const baseURL = API_URL.replace(/\/api\/?$/, '');
    const response = await api.get(relativeUrl, { baseURL, responseType: 'blob' });
    return URL.createObjectURL(response.data);
  },
};

// MCP credentials API (workspace owner only) - revocable bearer tokens for
// an agent harness to talk to this workspace's MCP server.
export const mcpCredentialsAPI = {
  list: async (): Promise<MCPCredential[]> => {
    const response = await api.get('/mcp-credentials');
    return response.data;
  },

  create: async (name: string, scope: MCPCredentialScope = 'read_write'): Promise<MCPCredentialCreated> => {
    const response = await api.post('/mcp-credentials', { name, scope });
    return response.data;
  },

  revoke: async (credentialId: number): Promise<{ message: string }> => {
    const response = await api.delete(`/mcp-credentials/${credentialId}`);
    return response.data;
  },
};

export interface AdminListQuery {
  search?: string;
  skip: number;
  limit: number;
}

// Admin API - every call is a 404 for anyone but the site's operator.
export const adminAPI = {
  getOverview: async (): Promise<AdminOverview> => {
    const response = await api.get('/admin/overview');
    return response.data;
  },

  listUsers: async (params: AdminListQuery): Promise<{ rows: AdminUser[]; total: number }> => {
    const { data } = await api.get('/admin/users', { params });
    return { rows: data.users, total: data.total };
  },

  listWorkspaces: async (params: AdminListQuery): Promise<{ rows: AdminWorkspace[]; total: number }> => {
    const { data } = await api.get('/admin/workspaces', { params });
    return { rows: data.workspaces, total: data.total };
  },
};
