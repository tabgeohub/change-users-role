export type Session = {
  signed_in: boolean;
  can_manage: boolean;
  organization: string;
  account: string;
  full_name: string;
  user_type: string;
  role: string;
  people_ready?: boolean;
  people_count?: number;
  dummy_username?: string;
  keycloak_enabled?: boolean;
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
