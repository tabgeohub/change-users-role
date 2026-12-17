export type Session = {
  signed_in: boolean;
  can_manage: boolean;
  can_request?: boolean;
  app_role?: "" | "admin" | "requester" | "viewer";
  organization: string;
  account: string;
  full_name: string;
  user_type: string;
  role: string;
  email?: string;
  people_ready?: boolean;
  people_count?: number;
  dummy_username?: string;
  keycloak_enabled?: boolean;
  admin_email_configured?: boolean;
};

export type Person = {
  id?: string;
  username: string;
  full_name: string;
  user_type: string;
  user_type_id?: string;
  role: string;
  role_id?: string;
};

export type GroupRecipient = Person & {
  group_role?: string;
};

export type ItemRecipients = {
  groups: { id: string; title: string }[];
  managers: GroupRecipient[];
  members: GroupRecipient[];
};

export type ContentItem = {
  id: string;
  title: string;
  type: string;
  folder: string;
  created: number | null;
  modified: number | null;
  access: string;
  groups: string[];
  rollback?: { old_owner: string; old_folder: string; date: string } | null;
};

export type ContentGroup = {
  id: string;
  title: string;
  owner: string;
};

export type LicenseOption = {
  id: string;
  name: string;
  description: string;
  assigned: number;
  remaining: number | null;
  privileges: string[];
  restrictions: string[];
  included_apps?: string[];
  extensions?: string[];
  cannot_own?: boolean;
  privilege_codes?: string[];
};

export type MemberRecord = Person & {
  user_type_id: string;
  role_id: string;
};

export type NamedId = {
  id: string;
  name: string;
};

export type PortalExtension = {
  id: string;
  name: string;
  description: string;
  icon: string | null;
  transferable: boolean;
  addon_assigned: number;
  addon_total: number | null;
  addon_remaining: number | null;
  unlimited: boolean;
  included_members: number;
  included_user_types: NamedId[];
  eligible_user_types: NamedId[];
  roles: NamedId[];
  any_role: boolean;
  privileges: string[];
  note: string;
  requirements_known: boolean;
};

export type ExtensionHolder = Person & {
  has_addon: boolean;
};

export type OwnershipResult = {
  owner_query: string;
  target_query: string;
  owner: Person | null;
  target: Person | null;
  same_user: boolean;
  records: ContentItem[] | ContentGroup[];
  message?: string;
  ok?: boolean;
};

export type ActivityEvent = {
  id: number;
  created_at: string;
  actor_username: string;
  actor_full_name: string;
  organization: string;
  portal_url: string;
  action: string;
  summary: string;
  target_username: string;
  details: Record<string, unknown>;
};

export type LoginWeekUser = {
  username: string;
  full_name: string;
  logins: number;
  last_login_at: string;
};

export type LoginWeekSummary = {
  days: number;
  total_logins: number;
  users: LoginWeekUser[];
};

export type HistoryResult = {
  events: ActivityEvent[];
  total: number;
  limit: number;
  offset: number;
  logins_last_week?: LoginWeekSummary;
  scope?: "self" | "organization";
};

export type LicenseActivityUser = Person & {
  changes: number;
  last_change_at: string;
  activity: string[];
  logins: number;
  last_login_at: string;
};

export type LicenseActivityTab = {
  id: string;
  label: string;
  active: LicenseActivityUser[];
  inactive: LicenseActivityUser[];
  active_count: number;
  inactive_count: number;
  total: number;
};

export type LicenseActivityResult = {
  days: number;
  source?: string;
  matched_portal?: boolean;
  tabs: LicenseActivityTab[];
};
