import { formatDate } from "./dates";
import { sharingLabel } from "./GroupTitles";
import type { ExportColumn } from "./export";
import type { ContentGroup, ContentItem, ExtensionHolder, Person } from "./types";

export const personColumns: ExportColumn<Person>[] = [
  { header: "Name", value: (row) => row.full_name || row.username },
  { header: "Username", value: (row) => row.username },
  { header: "Id", value: (row) => row.id || row.username },
  { header: "User type", value: (row) => row.user_type },
  { header: "Role", value: (row) => row.role },
];

export const extensionHolderColumns: ExportColumn<ExtensionHolder>[] = [
  ...personColumns,
  { header: "License", value: (row) => (row.has_addon ? "Add-on" : "Included with user type") },
];

export const itemColumns: ExportColumn<ContentItem | {
  id: string;
  title: string;
  type: string;
  owner?: string;
  folder?: string;
  created: number | null;
  modified: number | null;
  access: string;
  groups: string[];
}>[] = [
  { header: "Title", value: (row) => row.title },
  { header: "Type", value: (row) => row.type || "" },
  { header: "Owner", value: (row) => ("owner" in row ? row.owner || "" : "") },
  { header: "Folder", value: (row) => ("folder" in row ? row.folder || "" : "") },
  { header: "Created", value: (row) => formatDate(row.created) },
  { header: "Last modified", value: (row) => formatDate(row.modified) },
  { header: "Sharing", value: (row) => sharingLabel(row.access) },
  { header: "Groups", value: (row) => (row.groups || []).join("; ") },
];

export const groupColumns: ExportColumn<ContentGroup>[] = [
  { header: "Title", value: (row) => row.title },
  { header: "Owner", value: (row) => row.owner || "" },
  { header: "Id", value: (row) => row.id },
];
