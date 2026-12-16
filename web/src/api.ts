import type {
  ContentGroup,
  ContentItem,
  ExtensionHolder,
  HistoryResult,
  LicenseActivityResult,
  LicenseOption,
  ItemRecipients,
  MemberRecord,
  OwnershipResult,
  Person,
  PortalExtension,
  Session,
} from "./types";

export type MemberDetail = {
  member: MemberRecord;
  user_types: LicenseOption[];
  roles: LicenseOption[];
  item_count: number;
  group_count: number;
  admin_count: number;
  items: ContentItem[];
  groups: ContentGroup[];
};

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      Accept: "application/json",
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });
  const data = (await response.json().catch(() => ({}))) as { error?: string };
  if (!response.ok) {
    throw new ApiError(data.error || "Request failed.", response.status);
  }
  return data as T;
}

export const emptySession: Session = {
  signed_in: false,
  can_manage: false,
  can_request: false,
  app_role: "",
  organization: "",
  account: "",
  full_name: "",
  user_type: "",
  role: "",
  email: "",
  people_ready: false,
  people_count: 0,
  dummy_username: "dummy",
  keycloak_enabled: false,
  admin_email_configured: false,
};

export function getSession(signal?: AbortSignal) {
  return request<Session>("/api/session", { signal });
}

export function signIn(portalUrl: string, username: string, password: string) {
  return request<Session>("/api/session", {
    method: "POST",
    body: JSON.stringify({ portal_url: portalUrl, username, password }),
  });
}

export function signOut() {
  return request<Session>("/api/session", { method: "DELETE" });
}

export function searchAll(text: string, kind: "users" | "items" | "groups", signal?: AbortSignal) {
  const query = new URLSearchParams({ kind });
  if (text) query.set("q", text);
  return request<{
    query: string;
    kind: string;
    people: Person[];
    items: { id: string; title: string; type: string; owner: string; created: number | null; modified: number | null; access: string; groups: string[] }[];
    groups: ContentGroup[];
    truncated: boolean;
  }>(`/api/search?${query}`, { signal });
}

export function getPeople(signal?: AbortSignal) {
  return request<{ people: Person[]; count: number }>("/api/people", { signal });
}

export function searchUser(text: string, signal?: AbortSignal, options?: { username?: string; details?: boolean }) {
  const query = new URLSearchParams();
  if (text) query.set("q", text);
  if (options?.username) query.set("username", options.username);
  if (options?.details) query.set("details", "1");
  return request<{
    query: string;
    people: Person[];
    person: Person | null;
    items: ContentItem[];
    groups: ContentGroup[];
    truncated: boolean;
  }>(`/api/users?${query}`, { signal });
}

export function getMember(username: string, signal?: AbortSignal) {
  return request<MemberDetail>(`/api/members/${encodeURIComponent(username)}`, { signal });
}

export function reassignMemberContent(
  username: string,
  target: string,
  kinds: ("items" | "groups")[],
  ids?: { item_ids?: string[]; group_ids?: string[] },
) {
  return request<{ ok: boolean; message: string; item_count: number; group_count: number; items: ContentItem[]; groups: ContentGroup[] }>(
    `/api/members/${encodeURIComponent(username)}/reassign`,
    { method: "POST", body: JSON.stringify({ target, kinds, item_ids: ids?.item_ids || [], group_ids: ids?.group_ids || [] }) },
  );
}

export function updateMember(username: string, userType: string, role: string) {
  return request<MemberDetail>(
    `/api/members/${encodeURIComponent(username)}`,
    { method: "POST", body: JSON.stringify({ user_type: userType, role }) },
  );
}

export type ExtensionUsers = {
  extension: PortalExtension;
  holders: ExtensionHolder[];
  eligible: Person[];
  ok?: boolean;
  message?: string;
};

export function getExtensions(signal?: AbortSignal) {
  return request<{ extensions: PortalExtension[] }>("/api/extensions", { signal });
}

export function getExtensionUsers(extensionId: string, signal?: AbortSignal) {
  return request<ExtensionUsers>(`/api/extensions/${encodeURIComponent(extensionId)}/users`, { signal });
}

export function assignExtension(extensionId: string, username: string) {
  return request<ExtensionUsers>(`/api/extensions/${encodeURIComponent(extensionId)}/assign`, {
    method: "POST",
    body: JSON.stringify({ username }),
  });
}

export function transferExtension(extensionId: string, source: string, target: string) {
  return request<ExtensionUsers>(`/api/extensions/${encodeURIComponent(extensionId)}/transfer`, {
    method: "POST",
    body: JSON.stringify({ source, target }),
  });
}

export function getCatalog(signal?: AbortSignal) {
  return request<{ user_types: LicenseOption[]; roles: LicenseOption[] }>("/api/catalog", { signal });
}

export function getOwnership(kind: "items" | "groups", owner: string, target?: string, signal?: AbortSignal) {
  const query = new URLSearchParams({ owner });
  if (target) query.set("target", target);
  return request<OwnershipResult>(`/api/${kind}?${query}`, { signal });
}

export function moveOwnership(kind: "items" | "groups", owner: string, target: string, ids: string[]) {
  return request<OwnershipResult>(`/api/${kind}`, {
    method: "POST",
    body: JSON.stringify({ owner, target, ids }),
  });
}

export function getItemRecipients(owner: string, ids: string[], signal?: AbortSignal) {
  const query = new URLSearchParams({ owner, ids: ids.join(",") });
  return request<ItemRecipients>(`/api/items/recipients?${query}`, { signal });
}

export function rollbackOwnership(owner: string, ids: string[]) {
  return request<OwnershipResult>("/api/items/rollback", {
    method: "POST",
    body: JSON.stringify({ owner, ids }),
  });
}

export function getHistory(options?: { action?: string; limit?: number; offset?: number }, signal?: AbortSignal) {
  const query = new URLSearchParams();
  if (options?.action) query.set("action", options.action);
  if (options?.limit != null) query.set("limit", String(options.limit));
  if (options?.offset != null) query.set("offset", String(options.offset));
  const suffix = query.toString();
  return request<HistoryResult>(`/api/history${suffix ? `?${suffix}` : ""}`, { signal });
}

export function sendAdminRequest(input: { category: string; subject: string; message: string; email?: string }) {
  return request<{ ok: boolean; message: string }>("/api/requests", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function getLicenseActivity(signal?: AbortSignal) {
  return request<LicenseActivityResult>("/api/license-activity", { signal });
}
