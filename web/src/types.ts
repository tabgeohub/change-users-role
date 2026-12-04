export type Session = {
  signed_in: boolean;
  can_manage: boolean;
  organization: string;
  account: string;
  full_name: string;
  user_type: string;
  role: string;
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

export type ContentItem = {
  id: string;
  title: string;
  type: string;
  folder: string;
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
