export type LocationType = 'area' | 'container' | 'bin';

export interface Workspace {
  id: number;
  name: string;
}

export type MembershipRole = 'owner' | 'member' | 'borrower';

export interface Membership {
  workspace: Workspace;
  role: MembershipRole;
}

export interface Member {
  user_id: number;
  username: string;
  email: string | null;
  // What they're called here, if they or the owner said.
  name: string | null;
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
  // Who has some or all of it, and how many are left here.
  loans: Loan[];
  available: number;
  // What people have to be trained for before they can take it.
  training: { id: number; name: string } | null;
}

export interface Loan {
  id: number;
  // Null once the item is deleted.
  item_id: number | null;
  item_name: string;
  quantity: number;
  borrower_user_id: number | null;
  borrower_name: string | null;
  taken_at: string;
  due_on: string | null; // YYYY-MM-DD
  returned_at: string | null;
  overdue: boolean;
  mine: boolean;
}

export interface LoanList {
  loans: Loan[];
  total: number;
}

export type LoanStatus = 'open' | 'overdue' | 'returned' | 'all';

export type WebhookEvent =
  | 'item.created'
  | 'item.updated'
  | 'item.deleted'
  | 'item.checked_out'
  | 'item.returned'
  | 'item.overdue';

export interface Webhook {
  id: number;
  url: string;
  events: WebhookEvent[];
  created_at: string;
  last_success_at: string | null;
  last_error: string | null;
  last_error_at: string | null;
}

export interface ItemCheckOut {
  // Left out, it's whoever is signed in.
  borrower?: string;
  // Left out, it's all that are left.
  quantity?: number;
  // Left out, it follows the workspace's usual length. Null is no due date.
  due_on?: string | null;
}

export interface ItemCheckIn {
  area?: string | null;
  container?: string | null;
  bin?: string | null;
  // Whose is back, when there's more than one loan, and how many.
  loan_id?: number;
  quantity?: number;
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
  // On an update, '' means none is needed.
  training_id?: number | '' | null;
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

export type ItemSort = 'relevance' | 'newest' | 'updated' | 'name' | 'quantity' | 'value';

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
  search_id: string | null; // null when search is local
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
  location_ids?: number[];
  item_ids?: number[];
  sheet: string;
  skip: number;
  outlines: boolean;
}

export interface LabelItem {
  id: number;
  name: string;
  inside: string;
}

// Someone who borrows without an account.
export interface Person {
  id: number;
  name: string;
}

// A member ("m1") or someone without an account ("p1").
export interface TrainingCandidate {
  key: string;
  name: string;
}

export interface Training {
  id: number;
  name: string;
  item_count: number;
  people: (TrainingCandidate & { trained_at: string })[];
}

export interface Desk {
  id: number;
  name: string;
  created_at: string;
  last_used_at: string | null;
}

// The link and its code are only shown once.
export interface DeskCreated extends Desk {
  url: string;
  qr: string;
}

// What a front desk tablet gets to see.
export interface DeskInfo {
  name: string;
  workspace_name: string | null;
}

export interface DeskPerson {
  key: string;
  name: string;
}

export interface DeskLoan {
  id: number;
  quantity: number;
  borrower_name: string | null;
  due_on: string | null;
}

export interface DeskItem {
  id: number;
  name: string;
  place: string;
  quantity: number;
  available: number;
  loans: DeskLoan[];
  training: string | null;
}

// Both null while it's off.
export interface JoinLink {
  url: string | null;
  qr: string | null;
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
