import { Table } from "../Table";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, getItemRecipients, getMember, reassignMemberContent, updateMember } from "../api";
import { useSession } from "../App";
import { ExportButtons } from "../ExportButtons";
import { groupColumns, itemColumns } from "../exportColumns";
import { DestinationDialog, RecipientPickerDialog } from "./Confirm";
import { buttonClass, inputClass } from "./Connection";
import { formatDate } from "../dates";
import { GroupTitles, sharingLabel } from "../GroupTitles";
import { Paged } from "./paging";
import type { ContentGroup, ContentItem, ItemRecipients, LicenseOption, MemberRecord } from "../types";

export function MemberPage() {
  const { session } = useSession();
  const dummyUsername = session.dummy_username || "dummy";
  const { username = "" } = useParams();
  const [member, setMember] = useState<MemberRecord | null>(null);
  const [userTypes, setUserTypes] = useState<LicenseOption[]>([]);
  const [roles, setRoles] = useState<LicenseOption[]>([]);
  const [userType, setUserType] = useState("");
  const [role, setRole] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [itemCount, setItemCount] = useState(0);
  const [groupCount, setGroupCount] = useState(0);
  const [items, setItems] = useState<ContentItem[]>([]);
  const [groups, setGroups] = useState<ContentGroup[]>([]);
  const [contentTab, setContentTab] = useState<"items" | "groups">("items");
  const [adminCount, setAdminCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState(false);
  const [selectedItems, setSelectedItems] = useState<string[]>([]);
  const [selectedGroups, setSelectedGroups] = useState<string[]>([]);
  const [moving, setMoving] = useState(false);
  const [confirmReassign, setConfirmReassign] = useState(false);
  const [pickKind, setPickKind] = useState<"manager" | "member" | null>(null);
  const [recipients, setRecipients] = useState<ItemRecipients | null>(null);
  const [recipientsLoading, setRecipientsLoading] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    getMember(username, controller.signal)
      .then((result) => {
        setContentTab(result.items?.length ? "items" : "groups");
        setMember(result.member);
        setUserTypes(result.user_types);
        setRoles(result.roles);
        setUserType(result.member.user_type_id);
        setRole(result.member.role_id);
        setItemCount(result.item_count || 0);
        setGroupCount(result.group_count || 0);
        setItems(result.items || []);
        setGroups(result.groups || []);
        setSelectedItems([]);
        setSelectedGroups([]);
        setRecipients(null);
        setPickKind(null);
        setAdminCount(result.admin_count || 0);
      })
      .catch((exc) => {
        if (!controller.signal.aborted) setError(exc instanceof ApiError ? exc.message : "Could not load this member.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [username]);

  useEffect(() => {
    setPickKind(null);
    if (!username || selectedItems.length === 0 || selectedGroups.length > 0) {
      setRecipients(null);
      setRecipientsLoading(false);
      return;
    }
    const controller = new AbortController();
    setRecipientsLoading(true);
    getItemRecipients(username, selectedItems, controller.signal)
      .then(setRecipients)
      .catch(() => {
        if (!controller.signal.aborted) setRecipients(null);
      })
      .finally(() => {
        if (!controller.signal.aborted) setRecipientsLoading(false);
      });
    return () => controller.abort();
  }, [username, selectedItems, selectedGroups]);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError("");
    setNotice("");
    try {
      const result = await updateMember(username, userType, role);
      setMember(result.member);
      setUserTypes(result.user_types);
      setRoles(result.roles);
      setUserType(result.member.user_type_id);
      setRole(result.member.role_id);
      setItemCount(result.item_count || 0);
      setGroupCount(result.group_count || 0);
      setItems(result.items || []);
      setGroups(result.groups || []);
      setAdminCount(result.admin_count || 0);
      setNotice(`Updated ${result.member.full_name || result.member.username}.`);
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : "Could not update this member.");
    } finally {
      setPending(false);
    }
  }

  const selectedType = userTypes.find((item) => item.id === userType);
  const selectedRole = roles.find((item) => item.id === role);
  const dirty = !!member && (userType !== member.user_type_id || role !== member.role_id);
  const decision = member && selectedType && selectedRole
    ? changeBlockers({
        typeId: userType,
        roleId: role,
        typeName: selectedType.name,
        roleName: selectedRole.name,
        remaining: selectedType.remaining,
        cannotOwn: !!selectedType.cannot_own,
        currentType: member.user_type_id,
        currentRole: member.role_id,
        itemCount,
        groupCount,
        privilegeCodes: selectedRole.privilege_codes || [],
        adminCount,
      })
    : { reasons: [], reassign: [] as ("items" | "groups")[] };
  const blockers = decision.reasons;
  const reassign = decision.reassign;
  const moveKinds: ("items" | "groups")[] = [
    ...(selectedItems.length ? ["items"] as const : []),
    ...(selectedGroups.length ? ["groups"] as const : []),
  ];
  const itemsOnly = selectedItems.length > 0 && selectedGroups.length === 0;
  const groupNames = (recipients?.groups || []).map((group) => group.title).join(", ");
  const canUseCoManager = itemsOnly && (recipients?.managers.length || 0) > 0;
  const canUseCoMember = itemsOnly && !canUseCoManager && (recipients?.members.length || 0) > 0;

  function toggleId(kind: "items" | "groups", id: string) {
    const setSelected = kind === "items" ? setSelectedItems : setSelectedGroups;
    setSelected((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id]));
  }

  function askReassign() {
    if (moveKinds.length === 0) {
      setError("Select at least one item or group.");
      return;
    }
    setError("");
    setConfirmReassign(true);
  }

  async function onReassign(target: string) {
    const nextOwner = target.trim();
    if (!nextOwner || moveKinds.length === 0) return;
    setMoving(true);
    setError("");
    setNotice("");
    try {
      const result = await reassignMemberContent(username, nextOwner, moveKinds, {
        item_ids: selectedItems,
        group_ids: selectedGroups,
      });
      setItemCount(result.item_count);
      setGroupCount(result.group_count);
      setItems(result.items || []);
      setGroups(result.groups || []);
      setSelectedItems([]);
      setSelectedGroups([]);
      if (result.ok) setNotice(result.message);
      else setError(result.message || "Could not reassign them.");
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : "Could not reassign them.");
    } finally {
      setMoving(false);
      setConfirmReassign(false);
      setPickKind(null);
    }
  }

  if (loading) return <p className="text-slate-500">Loading member…</p>;
  if (!member) return <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-red-800">{error || "Member not found."}</p>;

  return (
    <>
      <p><Link className="text-accent" to={`/users/many?q=${encodeURIComponent(member.username)}`}>Users</Link></p>
      {notice && <p role="status" className="rounded-md bg-green-50 px-3 py-2 text-green-800">{notice}</p>}
      {error && <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      <section className="panel">
        <h2 className="text-xl font-semibold">Licenses still available</h2>
        <div className="mt-4 grid gap-6 md:grid-cols-2">
          <div>
            <h3 className="font-semibold">User types</h3>
            <div className="mt-2 flex flex-wrap gap-2">
              {userTypes.map((item) => (
                <div key={item.id} className={`min-w-36 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 ${item.remaining === 0 ? "opacity-60" : ""}`}>
                  <strong className="block text-sm">{item.name}</strong>
                  <span className="text-sm text-slate-500">{item.remaining == null ? "Available" : `${item.remaining} remaining`}</span>
                </div>
              ))}
            </div>
          </div>
          <div>
            <h3 className="font-semibold">Roles</h3>
            <div className="mt-2 flex flex-wrap gap-2">
              {roles.map((item) => (
                <div key={item.id} className="min-w-36 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
                  <strong className="block text-sm">{item.name}</strong>
                  <span className="text-sm text-slate-500">{item.assigned || 0} member{item.assigned === 1 ? "" : "s"}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>
      <section className="panel">
        <h2 className="text-xl font-semibold">{member.full_name || member.username}</h2>
        <p className="mt-1 font-mono text-sm text-slate-500">{member.username}</p>
        <p className="mt-2 text-slate-600">Now {member.user_type} · {member.role}</p>
        <form onSubmit={onSubmit} className="mt-4 grid max-w-xl gap-3">
          <label className="grid gap-1 text-sm font-semibold">
            User type
            <select value={userType} onChange={(event) => { setUserType(event.target.value); setError(""); }} className={inputClass}>
              {userTypes.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}{item.remaining != null ? ` — ${item.remaining} remaining` : ""}
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-sm font-semibold">
            Role
            <select value={role} onChange={(event) => { setRole(event.target.value); setError(""); }} className={inputClass}>
              {roles.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name} — {item.assigned || 0} member{item.assigned === 1 ? "" : "s"}
                </option>
              ))}
            </select>
          </label>
          {blockers.length > 0 && (
            <div className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-900" role="alert">
              <p className="font-semibold">This change is blocked</p>
              <ul className="mt-1 list-disc pl-5">
                {blockers.map((reason) => <li key={reason}>{reason}</li>)}
              </ul>
              {reassign.length > 0 && (
                <p className="mt-2">Select the items or groups below and reassign them to another member first.</p>
              )}
            </div>
          )}
          <button type="submit" disabled={pending || !dirty || blockers.length > 0} className={buttonClass}>
            {pending ? "Updating…" : "Update member"}
          </button>
        </form>
          <div className="mt-6 min-w-0">
            <div className="mb-4 flex flex-wrap gap-2">
              <button type="button" disabled={moving || moveKinds.length === 0} onClick={askReassign} className={buttonClass}>
                {moving ? "Reassigning…" : reassignLabel(moveKinds.length ? moveKinds : reassign)}
              </button>
              {itemsOnly && recipientsLoading && <p className="self-center text-sm text-slate-500">Checking group membership…</p>}
              {canUseCoManager && (
                <button type="button" disabled={moving} onClick={() => setPickKind("manager")} className={buttonClass}>
                  Reassign selected items to co-manager
                </button>
              )}
              {canUseCoMember && (
                <button type="button" disabled={moving} onClick={() => setPickKind("member")} className={buttonClass}>
                  Reassign selected items to co-member
                </button>
              )}
            </div>
            <div className="flex gap-2" role="tablist" aria-label="Member content">
              {(["items", "groups"] as const).map((tab) => (
                <button
                  key={tab}
                  type="button"
                  role="tab"
                  id={`member-${tab}-tab`}
                  aria-controls={`member-${tab}-panel`}
                  aria-selected={contentTab === tab}
                  tabIndex={contentTab === tab ? 0 : -1}
                  onClick={() => setContentTab(tab)}
                  onKeyDown={(event) => {
                    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
                    event.preventDefault();
                    const next = event.key === "Home" ? "items" : event.key === "End" ? "groups" : tab === "items" ? "groups" : "items";
                    setContentTab(next);
                    document.getElementById(`member-${next}-tab`)?.focus();
                  }}
                  className={`rounded-md px-4 py-2 text-sm font-semibold ${contentTab === tab ? "bg-accent text-white" : "text-slate-600 hover:bg-slate-50"}`}
                >
                  {tab === "items" ? `Items (${items.length})` : `Groups (${groups.length})`}
                </button>
              ))}
            </div>
              <div id="member-items-panel" role="tabpanel" aria-labelledby="member-items-tab" tabIndex={0} hidden={contentTab !== "items"} className="mt-4 min-w-0">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                  <p className="text-sm text-slate-500">{reassign.includes("items") ? "These items must be reassigned before applying the selected user type or role." : "Items currently owned by this member."}</p>
                  <ExportButtons filename={`${member.username}-items`} columns={itemColumns} rows={items} />
                </div>
                {items.length === 0 && <p className="empty-state">This member has no items to reassign.</p>}
                {items.length > 0 && <Paged items={items} resetKey={member.username}>
                  {(rows) => {
                    const pageIds = rows.map((item) => item.id);
                    const pageSelected = pageIds.length > 0 && pageIds.every((id) => selectedItems.includes(id));
                    return (
                    <div className="mt-2 overflow-x-auto">
                      <Table className="w-full text-left text-sm">
                        <thead className="text-slate-500">
                          <tr>
                            <th className="w-10 py-2">
                              <input
                                type="checkbox"
                                aria-label="Select page"
                                checked={pageSelected}
                                onChange={() => setSelectedItems((current) => pageSelected ? current.filter((id) => !pageIds.includes(id)) : [...new Set([...current, ...pageIds])])}
                              />
                            </th>
                            <th>Title</th><th>Type</th><th>Folder</th><th>Created</th><th>Last modified</th><th>Sharing</th><th>Groups</th>
                          </tr>
                        </thead>
                        <tbody>
                          {rows.map((item) => (
                            <tr key={item.id} className="border-t border-slate-100">
                              <td className="py-2">
                                <input type="checkbox" aria-label={item.title} checked={selectedItems.includes(item.id)} onChange={() => toggleId("items", item.id)} />
                              </td>
                              <td className="pr-3">{item.title}</td>
                              <td className="pr-3">{item.type || "—"}</td>
                              <td className="pr-3">{item.folder || "Root"}</td>
                              <td className="pr-3">{formatDate(item.created)}</td>
                              <td className="pr-3">{formatDate(item.modified)}</td>
                              <td className="pr-3">{sharingLabel(item.access)}</td>
                              <td><GroupTitles groups={item.groups} /></td>
                            </tr>
                          ))}
                        </tbody>
                      </Table>
                    </div>
                    );
                  }}
                </Paged>}
              </div>
              <div id="member-groups-panel" role="tabpanel" aria-labelledby="member-groups-tab" tabIndex={0} hidden={contentTab !== "groups"} className="mt-4 min-w-0">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                  <p className="text-sm text-slate-500">{reassign.includes("groups") ? "These groups must be reassigned before applying the selected user type or role." : "Groups currently owned by this member."}</p>
                  <ExportButtons filename={`${member.username}-groups`} columns={groupColumns} rows={groups} />
                </div>
                {groups.length === 0 && <p className="empty-state">This member has no groups to reassign.</p>}
                {groups.length > 0 && <Paged items={groups} resetKey={member.username}>
                  {(rows) => {
                    const pageIds = rows.map((group) => group.id);
                    const pageSelected = pageIds.length > 0 && pageIds.every((id) => selectedGroups.includes(id));
                    return (
                    <Table className="mt-2 w-full text-left text-sm">
                      <thead className="text-slate-500">
                        <tr>
                          <th className="w-10 py-2">
                            <input
                              type="checkbox"
                              aria-label="Select page"
                              checked={pageSelected}
                              onChange={() => setSelectedGroups((current) => pageSelected ? current.filter((id) => !pageIds.includes(id)) : [...new Set([...current, ...pageIds])])}
                            />
                          </th>
                          <th>Title</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rows.map((group) => (
                          <tr key={group.id} className="border-t border-slate-100">
                            <td className="py-2">
                              <input type="checkbox" aria-label={group.title} checked={selectedGroups.includes(group.id)} onChange={() => toggleId("groups", group.id)} />
                            </td>
                            <td>{group.title}</td>
                          </tr>
                        ))}
                      </tbody>
                    </Table>
                    );
                  }}
                </Paged>}
              </div>
          </div>
      </section>
      {confirmReassign && (
        <DestinationDialog
          title="Reassign to another user"
          dummyUsername={dummyUsername}
          pending={moving}
          confirmLabel={reassignLabel(moveKinds)}
          managers={itemsOnly ? recipients?.managers : undefined}
          members={itemsOnly ? recipients?.members : undefined}
          groupNames={groupNames || undefined}
          excludeUsername={member.username}
          onConfirm={(target) => void onReassign(target)}
          onCancel={() => { if (!moving) setConfirmReassign(false); }}
          description={
            <p>
              Reassign {reassignSummary(moveKinds, selectedItems.length, selectedGroups.length)} from <span className="font-mono">{member.username}</span>. Choose the dummy user or a new user.
            </p>
          }
        />
      )}
      {pickKind && member && (
        <RecipientPickerDialog
          title={pickKind === "manager" ? "Reassign items to a co-manager" : "Reassign items to a co-member"}
          people={pickKind === "manager" ? recipients?.managers || [] : recipients?.members || []}
          pending={moving}
          confirmLabel={pickKind === "manager" ? "Reassign to co-manager" : "Reassign to co-member"}
          onConfirm={(target) => void onReassign(target)}
          onCancel={() => { if (!moving) setPickKind(null); }}
          description={
            <p>
              Group membership stays the same. Reassign {selectedItems.length} item{selectedItems.length === 1 ? "" : "s"} from <span className="font-mono">{member.username}</span>
              {groupNames ? <> in {groupNames}</> : null} to another {pickKind === "manager" ? "manager" : "member"} of the group
              {pickKind === "manager" ? ". The current owner is also a co-manager" : ""}.
            </p>
          }
        />
      )}
    </>
  );
}

function reassignSummary(kinds: ("items" | "groups")[], itemCount: number, groupCount: number) {
  const parts: string[] = [];
  if (kinds.includes("items")) parts.push(`${itemCount} item${itemCount === 1 ? "" : "s"}`);
  if (kinds.includes("groups")) parts.push(`${groupCount} group${groupCount === 1 ? "" : "s"}`);
  if (parts.length === 2) return `${parts[0]} and ${parts[1]}`;
  return parts[0] || "them";
}

function reassignLabel(kinds: ("items" | "groups")[]) {
  if (kinds.includes("items") && kinds.includes("groups")) return "Reassign selected items and groups";
  if (kinds.includes("items")) return "Reassign selected items";
  if (kinds.includes("groups")) return "Reassign selected groups";
  return "Reassign selected";
}

function changeBlockers(input: {
  typeId: string;
  roleId: string;
  typeName: string;
  roleName: string;
  remaining: number | null;
  cannotOwn: boolean;
  currentType: string;
  currentRole: string;
  itemCount: number;
  groupCount: number;
  privilegeCodes: string[];
  adminCount: number;
}) {
  const reasons: string[] = [];
  const reassign: ("items" | "groups")[] = [];
  const typeChanged = input.typeId !== input.currentType;
  const roleChanged = input.roleId !== input.currentRole;
  if (typeChanged && input.remaining === 0) {
    reasons.push(`No ${input.typeName} licenses are left.`);
  }
  const typeBlocksOwnership = typeChanged && input.cannotOwn;
  if (typeBlocksOwnership) {
    if (input.itemCount) {
      const noun = input.itemCount === 1 ? "item" : "items";
      reasons.push(`This member owns ${input.itemCount} ${noun}. Move them before changing the user type to ${input.typeName}.`);
      reassign.push("items");
    }
    if (input.groupCount) {
      const noun = input.groupCount === 1 ? "group" : "groups";
      reasons.push(`This member owns ${input.groupCount} ${noun}. Move them before changing the user type to ${input.typeName}.`);
      reassign.push("groups");
    }
  }
  if (roleChanged && !typeBlocksOwnership) {
    if (input.itemCount && roleCannotOwnItems(input.roleId, input.privilegeCodes)) {
      const noun = input.itemCount === 1 ? "item" : "items";
      reasons.push(`This member owns ${input.itemCount} ${noun}. Move them before changing the role to ${input.roleName}.`);
      reassign.push("items");
    }
    if (input.groupCount && roleCannotOwnGroups(input.roleId, input.privilegeCodes)) {
      const noun = input.groupCount === 1 ? "group" : "groups";
      reasons.push(`This member owns ${input.groupCount} ${noun}. Move them before changing the role to ${input.roleName}.`);
      reassign.push("groups");
    }
  }
  if (input.currentRole === "org_admin" && input.roleId !== "org_admin" && input.adminCount <= 1) {
    reasons.push("This is the only administrator. Assign another administrator before changing this role.");
  }
  if (typeChanged || roleChanged) {
    const conflicts = roleConflicts(input.typeId, input.roleId, input.privilegeCodes);
    if (conflicts.length) {
      const detail = conflicts.length === 1
        ? conflicts[0]
        : conflicts.length === 2
          ? `${conflicts[0]} and ${conflicts[1]}`
          : `${conflicts.slice(0, -1).join(", ")}, and ${conflicts[conflicts.length - 1]}`;
      reasons.push(`The ${input.roleName} role ${detail}, which a ${input.typeName} cannot do.`);
    }
  }
  return { reasons, reassign };
}

const VIEW_ONLY_ROLES = ["iaaaaaaaaaaaaaaa", "ibbbbbbbbbbbbbbb"];

function roleCannotOwnItems(roleId: string, privilegeCodes: string[]) {
  if (privilegeCodes.length) return !privilegeCodes.includes("portal:user:createItem");
  return VIEW_ONLY_ROLES.includes(roleId.toLowerCase());
}

function roleCannotOwnGroups(roleId: string, privilegeCodes: string[]) {
  if (privilegeCodes.length) return !privilegeCodes.includes("portal:user:createGroup");
  return VIEW_ONLY_ROLES.includes(roleId.toLowerCase());
}

function roleConflicts(typeId: string, roleId: string, privilegeCodes: string[]) {
  const kind = typeKind(typeId);
  if (!kind) return [];
  const roleKey = roleId.toLowerCase();
  if (!privilegeCodes.length) {
    if (["org_admin", "org_publisher", "org_user"].includes(roleKey) && ["viewer", "contributor", "mobile", "storyteller", "insights", "indoors"].includes(kind)) {
      return ["includes organization or publishing privileges"];
    }
    if (roleKey === "ibbbbbbbbbbbbbbb" && kind === "viewer") return ["can edit data"];
    return [];
  }
  const reasons: string[] = [];
  if (privilegeCodes.some((code) => code.startsWith("portal:admin:"))) reasons.push("includes organization administration");
  if (privilegeCodes.some((code) => code.startsWith("portal:publisher:"))) reasons.push("can publish layers");
  if (["viewer", "contributor", "mobile"].includes(kind) && privilegeCodes.some((code) => code.startsWith("portal:user:create"))) {
    reasons.push("can create items or groups");
  }
  if (["viewer", "contributor", "mobile"].includes(kind) && privilegeCodes.some((code) => code.startsWith("portal:user:share"))) {
    reasons.push("can share content");
  }
  if (kind === "viewer" && privilegeCodes.some((code) => code.startsWith("features:"))) {
    reasons.push("can edit data");
  }
  if (["storyteller", "insights", "indoors"].includes(kind) && privilegeCodes.some((code) => code.startsWith("portal:user:createGroup"))) {
    reasons.push("can create groups");
  }
  return reasons;
}

function typeKind(typeId: string) {
  const key = typeId.toLowerCase();
  if (key === "viewerut" || key === "basicut" || key === "liteut") return "viewer";
  if (key === "editorut" || key === "standardut") return "contributor";
  if (key === "fieldworkerut") return "mobile";
  if (key === "storytellerut") return "storyteller";
  if (key === "insightsanalystut") return "insights";
  if (key === "indoorsuserut") return "indoors";
  return null;
}
