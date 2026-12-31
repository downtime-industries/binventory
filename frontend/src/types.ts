export type LocationType = 'area' | 'container' | 'bin';

export interface Workspace {
  id: number;
  name: string;
}

export type MembershipRole = 'owner' | 'member';

export interface Membership {
  workspace: Workspace;
  role: MembershipRole;
}

export interface Member {
  user_id: number;
  username: string;
  email: string | null;
  role: MembershipRole;
}

export interface InviteOut {
  token: string;
  invite_url: string;
  email: string;
  role: MembershipRole;
  expires_at: string;
}

export interface InvitationPreview {
  workspace_name: string;
  email: string;
  role: MembershipRole;
  valid: boolean;
  account_exists: boolean;
}

export interface ClaimPreview {
  status: 'valid' | 'claimed' | 'expired';
  expires_at: string;
  // Empty unless the status is valid.
  inventory_name: string | null;
  item_count: number;
  item_names: string[];
}

export type MCPCredentialScope = 'read_only' | 'read_write';

export interface MCPCredential {
  id: number;
  name: string;
  token_prefix: string;
  scope: MCPCredentialScope;
  created_at: string;
  last_used_at: string | null;
}

export interface MCPCredentialCreated extends MCPCredential {
  token: string;
}

export interface LocationRef {
  id: number;
  name: string;
  type: LocationType;
}

export interface LocationBreadcrumb {
  area: LocationRef | null;
  container: LocationRef | null;
  bin: LocationRef | null;
}

export interface LocationSummary {
  id: number;
  name: string;
  type: LocationType;
  parent_id: number | null;
  parent_name: string | null;
  item_count: number;
  total_quantity: number;
}

export interface LocationDetail extends LocationSummary {
  breadcrumb: LocationBreadcrumb;
  children: LocationSummary[];
  children_total: number;
  items: Item[];
  attachments: Attachment[];
}

export interface Attachment {
  id: number;
  content_type: string;
  size_bytes: number;
  width: number;
  height: number;
  original_filename: string | null;
  created_at: string;
  url: string;
  thumbnail_url: string;
}

export interface Tag {
  id: number;
  name: string;
}

export interface TagWithCount extends Tag {
  item_count: number;
}

export interface TagDetail {
  id: number;
  name: string;
  item_count: number;
  total_quantity: number;
  areas: LocationSummary[];
  containers: LocationSummary[];
  bins: LocationSummary[];
  items: Item[];
}

export interface Item {
  id: number;
  name: string;
  description: string | null;
  quantity: number;
  cost: number;
  url: string | null;
  brand: string | null;
  model: string | null;
  serial_number: string | null;
  // Days, as YYYY-MM-DD
  purchase_date: string | null;
  warranty_until: string | null;
  created_at: string;
  updated_at: string;
  location: LocationBreadcrumb | null;
  tags: Tag[];
  attachments: Attachment[];
  checked_out_at: string | null;
  // The area/container/bin the item was pulled from when checked out - null
  // whenever the item isn't currently checked out.
  checked_out_from: LocationBreadcrumb | null;
}

export interface ItemCheckIn {
  area?: string | null;
  container?: string | null;
  bin?: string | null;
}

export interface ItemInput {
  name: string;
  description?: string | null;
  area?: string | null;
  container?: string | null;
  bin?: string | null;
  quantity?: number;
  cost?: number;
  url?: string | null;
  brand?: string | null;
  model?: string | null;
  serial_number?: string | null;
  // On an update, '' clears a date.
  purchase_date?: string | null;
  warranty_until?: string | null;
  tags?: string[];
}

export interface AutofillStatus {
  enabled: boolean;
  used: number;
  limit: number | null;
}

export interface AutofillResult {
  url: string;
  name: string;
  description: string | null;
  brand: string | null;
  model: string | null;
  cost: number | null;
  tags: string[];
  photo: { content_type: string; data: string } | null;
}

export type ItemSort = 'newest' | 'updated' | 'name' | 'quantity' | 'value';

export interface InventoryStats {
  item_count: number;
  total_quantity: number;
  total_value: number;
  checked_out_count: number;
  unplaced_count: number;
}

export interface SearchResult {
  items: Item[];
  total: number;
}

export interface AutocompleteResult {
  items: string[];
  areas: Omit<LocationRef, 'type'>[];
  containers: (Omit<LocationRef, 'type'> & { parent_name: string | null })[];
  bins: (Omit<LocationRef, 'type'> & { parent_name: string | null })[];
  tags: Tag[];
}

export interface Me {
  username: string;
  email: string | null;
  is_admin: boolean;
  has_password: boolean;
  two_factor: boolean;
  recovery_codes_left: number;
}

export interface TwoFactorSetup {
  secret: string;
  qr: string;
}

export interface AccountDeletionPreview {
  deleted: { name: string; item_count: number; paid_plan: string | null }[];
  left: string[];
  blocked: string[];
}

export interface AdminOverview {
  user_count: number;
  workspace_count: number;
  item_count: number;
  storage_bytes: number;
  days: { date: string; signups: number; active_workspaces: number }[];
  agent_periods: {
    days: number;
    keyless_starts: number;
    claims: number;
    expired: number;
    claim_rate: number | null;
  }[];
  unclaimed_count: number;
  agent_clients: { name: string | null; keyless_starts: number }[];
}

export interface AdminUser {
  id: number;
  username: string;
  email: string | null;
  created_at: string;
  workspace_count: number;
  sign_in: 'password' | 'github';
}

export interface AdminWorkspace {
  id: number;
  name: string;
  owner: string | null;
  member_count: number;
  item_count: number;
  storage_bytes: number;
  plan_name: string;
  created_at: string;
  last_activity_at: string;
  unclaimed: boolean;
  expires_at: string | null;
}

// An app asking to be connected. `host` is the site it proved it belongs to;
// without one, `name` is only what the app calls itself.
export interface ConnectRequest {
  name: string;
  host: string | null;
  returns_to: string;
  is_local: boolean;
  wants_write: boolean;
  cancel_url: string;
}

export interface ConnectedApp {
  id: number;
  name: string;
  can_write: boolean;
  connected_by: string;
  connected_at: string;
  last_used_at: string | null;
}

export interface LabelSheet {
  id: string;
  name: string;
  per_sheet: number;
}

export interface LabelSettings {
  address: string;
  opens_on_phones: boolean;
  sheets: LabelSheet[];
}

export interface LabelOptions {
  location_ids: number[];
  sheet: string;
  skip: number;
  outlines: boolean;
}

export interface LabelTarget {
  id: number;
  type: LocationType;
  workspace_id: number;
}

export interface ReportSummary {
  item_count: number;
  total_cost: number;
  without_cost: number;
  without_photo: number;
  without_serial_number: number;
  photos_included: boolean;
}

export interface ReportOptions {
  prepared_for?: string;
  address?: string;
  policy_number?: string;
  location_id?: number;
  min_cost?: number;
  photos: boolean;
  today: string; // YYYY-MM-DD, where the person is
}
