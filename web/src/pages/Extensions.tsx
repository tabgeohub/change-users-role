import { Table } from "../Table";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { ApiError, assignExtension, getExtensions, getExtensionUsers, transferExtension } from "../api";
import { ExportButtons } from "../ExportButtons";
import { extensionHolderColumns, personColumns } from "../exportColumns";
import type { ExtensionHolder, Person, PortalExtension } from "../types";
import { ConfirmDialog } from "./Confirm";
import { buttonClass, inputClass } from "./Connection";
import { PageControls, usePaged } from "./paging";

const PAGE = 10;
type View = "info" | "users" | "add" | "switch";

export function ExtensionsPage() {
  const [view, setView] = useState<View>("users");
  const [extensions, setExtensions] = useState<PortalExtension[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    getExtensions(controller.signal)
      .then((result) => {
        setExtensions(result.extensions);
        setSelectedId((current) => current || result.extensions[0]?.id || "");
      })
      .catch((exc) => {
        if (!controller.signal.aborted) setError(exc instanceof ApiError ? exc.message : "Could not load extensions.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, []);

  const selected = extensions.find((item) => item.id === selectedId) || null;

  function onExtensionChanged(next: PortalExtension) {
    setExtensions((current) => current.map((item) => (item.id === next.id ? next : item)));
  }

  return (
    <section className="panel">
      <h2 className="text-xl font-semibold">Extensions (add-ons)</h2>
      <p className="mt-2 text-slate-500">
        User type extensions and add-on licenses in this portal. A member can use an extension when the user type allows it and the role includes the privileges it needs.
      </p>
      <div className="mt-4 flex gap-2" role="tablist">
        <TabButton active={view === "users"} onClick={() => setView("users")}>Users</TabButton>
        <TabButton active={view === "add"} onClick={() => setView("add")}>Add</TabButton>
        <TabButton active={view === "switch"} onClick={() => setView("switch")}>Switch</TabButton>
        <TabButton active={view === "info"} onClick={() => setView("info")}>Info</TabButton>
      </div>
      {loading && <p className="mt-4 text-slate-500">Loading extensions…</p>}
      {error && <p role="alert" className="mt-4 rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      {!loading && !error && extensions.length === 0 && <p className="mt-4 text-slate-500">This portal has no extensions.</p>}
      {!loading && !error && extensions.length > 0 && view === "info" && <InfoTab extensions={extensions} />}
      {!loading && !error && extensions.length > 0 && view === "users" && (
        <UsersTab extensions={extensions} selectedId={selectedId} onSelect={setSelectedId} />
      )}
      {!loading && !error && extensions.length > 0 && view === "add" && selected && (
        <AddTab
          extensions={extensions}
          selected={selected}
          onSelect={setSelectedId}
          onChanged={onExtensionChanged}
        />
      )}
      {!loading && !error && extensions.length > 0 && view === "switch" && selected && (
        <SwitchTab
          extensions={extensions}
          selected={selected}
          onSelect={setSelectedId}
          onMoved={onExtensionChanged}
        />
      )}
    </section>
  );
}

function TabButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: string }) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      onClick={onClick}
      className={`rounded-md px-3 py-1.5 text-sm font-semibold ${active ? "bg-accent text-white" : "bg-slate-100 text-slate-700"}`}
    >
      {children}
    </button>
  );
}

function ExtensionIcon({ ext, size = "h-10 w-10" }: { ext: PortalExtension; size?: string }) {
  const [failedSource, setFailedSource] = useState<string | null>(null);
  const navigator = /navigator/i.test(ext.name) || /navigator/i.test(ext.id);
  const fallback = navigator ? "/icons/esri/arcgis-navigator.png" : "/icons/esri/arcgis-extension.png";
  const source = navigator ? fallback : ext.icon || fallback;

  return (
    <img
      src={failedSource === source ? fallback : source}
      alt=""
      width={48}
      height={48}
      className={`${size} shrink-0 object-contain`}
      onError={() => { if (source !== fallback) setFailedSource(source); }}
    />
  );
}

function ExtensionSelect({
  extensions,
  selectedId,
  onSelect,
}: {
  extensions: PortalExtension[];
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  const selected = extensions.find((item) => item.id === selectedId) || null;
  return (
    <div className="mt-4 flex flex-wrap items-center gap-3">
      {selected && <ExtensionIcon ext={selected} />}
      <label className="grid min-w-[16rem] flex-1 gap-1 text-sm font-semibold sm:max-w-md">
        Extension
        <select value={selectedId} onChange={(event) => onSelect(event.target.value)} className={inputClass}>
          {extensions.map((ext) => (
            <option key={ext.id} value={ext.id}>
              {ext.name} — {remainingLabel(ext)}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

function canAssign(ext: PortalExtension) {
  return ext.transferable && (ext.unlimited || ext.addon_remaining == null || ext.addon_remaining > 0);
}

function assignHint(ext: PortalExtension) {
  if (!ext.transferable) return "This extension comes with the user type.";
  return "No licenses remain.";
}

function InfoTab({ extensions }: { extensions: PortalExtension[] }) {
  return (
    <div className="mt-4 grid gap-4">
      {extensions.map((ext) => (
        <details key={ext.id} className="group rounded-lg border border-slate-200">
          <summary className="flex cursor-pointer items-center justify-between gap-3 p-4 [&::-webkit-details-marker]:hidden">
            <span className="flex min-w-0 items-center gap-3">
              <ExtensionIcon ext={ext} size="h-12 w-12" />
              <span className="min-w-0">
                <span className="block text-lg font-semibold">{ext.name}</span>
                <span className="mt-1 block text-sm font-normal text-slate-500">{remainingLabel(ext)}</span>
              </span>
            </span>
            <svg className="h-5 w-5 shrink-0 text-slate-400 transition-transform group-open:rotate-180" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
              <path fillRule="evenodd" d="M5.23 7.21a.75.75 0 0 1 1.06.02L10 11.17l3.71-3.94a.75.75 0 1 1 1.08 1.04l-4.25 4.5a.75.75 0 0 1-1.08 0l-4.25-4.5a.75.75 0 0 1 .02-1.06z" clipRule="evenodd" />
            </svg>
          </summary>
          <div className="px-4 pb-4">
            {ext.description && <p className="text-slate-700">{ext.description}</p>}
            <div className="mt-3 grid gap-4 md:grid-cols-2">
              <div>
                <h4 className="font-semibold">User type</h4>
                <p className="mt-1 text-sm text-slate-500">Included with</p>
                <NameList items={ext.included_user_types} empty="No user type includes this extension." />
                <p className="mt-2 text-sm text-slate-500">Can also be assigned to</p>
                <NameList items={ext.eligible_user_types} empty={ext.requirements_known ? "No other user type." : "The portal did not list other user types."} />
              </div>
              <div>
                <h4 className="font-semibold">Role</h4>
                {ext.any_role ? (
                  <p className="mt-1 text-slate-700">Any role can hold this extension.</p>
                ) : (
                  <NameList items={ext.roles} empty="No role includes the privileges this extension requires." />
                )}
                {ext.privileges.length > 0 && (
                  <>
                    <p className="mt-2 text-sm text-slate-500">Privileges the role needs</p>
                    <ul className="mt-1 list-disc pl-5 text-slate-700">
                      {ext.privileges.map((item) => <li key={item}>{item}</li>)}
                    </ul>
                  </>
                )}
              </div>
            </div>
            {ext.note && <p className="mt-3 text-sm text-slate-600">{ext.note}</p>}
          </div>
        </details>
      ))}
    </div>
  );
}

function NameList({ items, empty }: { items: { id: string; name: string }[]; empty: string }) {
  if (!items.length) return <p className="mt-1 text-slate-700">{empty}</p>;
  return (
    <ul className="mt-1 list-disc pl-5 text-slate-700">
      {items.map((item) => <li key={item.id}>{item.name}</li>)}
    </ul>
  );
}

function remainingLabel(ext: PortalExtension) {
  if (ext.unlimited) return "Unlimited licenses";
  if (ext.addon_remaining != null) {
    const assigned = ext.addon_total == null ? `${ext.addon_assigned} assigned` : `${ext.addon_assigned} of ${ext.addon_total} assigned`;
    return `${ext.addon_remaining} remaining · ${assigned}`;
  }
  if (ext.included_members) return `${ext.included_members} member${ext.included_members === 1 ? "" : "s"} have it with their user type`;
  return "No separate licenses";
}

function personSearchMatch(person: Person, text: string) {
  const needle = text.trim().toLowerCase();
  if (!needle) return true;
  return [person.full_name, person.username, person.id, person.user_type, person.user_type_id, person.role, person.role_id]
    .some((value) => String(value || "").toLowerCase().includes(needle));
}

function uniqueLabels(people: Person[], field: "user_type" | "role") {
  return [...new Set(people.map((person) => person[field]).filter(Boolean))].sort((a, b) => a.localeCompare(b));
}

function filterPeople<T extends Person>(people: T[], search: string, userType: string, role: string) {
  return people.filter((person) => {
    if (!personSearchMatch(person, search)) return false;
    if (userType && person.user_type !== userType) return false;
    if (role && person.role !== role) return false;
    return true;
  });
}

function EligibleFilters({
  search,
  onSearch,
  userType,
  onUserType,
  role,
  onRole,
  userTypes,
  roles,
}: {
  search: string;
  onSearch: (value: string) => void;
  userType: string;
  onUserType: (value: string) => void;
  role: string;
  onRole: (value: string) => void;
  userTypes: string[];
  roles: string[];
}) {
  return (
    <div className="mt-3 grid gap-3 sm:grid-cols-3">
      <label className="grid gap-1 text-sm font-semibold">
        Search
        <input value={search} onChange={(event) => onSearch(event.target.value)} placeholder="Name, username, type, or role" className={inputClass} />
      </label>
      <label className="grid gap-1 text-sm font-semibold">
        User type
        <select value={userType} onChange={(event) => onUserType(event.target.value)} className={inputClass}>
          <option value="">All user types</option>
          {userTypes.map((item) => <option key={item} value={item}>{item}</option>)}
        </select>
      </label>
      <label className="grid gap-1 text-sm font-semibold">
        Role
        <select value={role} onChange={(event) => onRole(event.target.value)} className={inputClass}>
          <option value="">All roles</option>
          {roles.map((item) => <option key={item} value={item}>{item}</option>)}
        </select>
      </label>
    </div>
  );
}

function UsersTab({
  extensions,
  selectedId,
  onSelect,
}: {
  extensions: PortalExtension[];
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  const selected = extensions.find((item) => item.id === selectedId) || null;
  const [holders, setHolders] = useState<ExtensionHolder[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [userType, setUserType] = useState("");
  const [role, setRole] = useState("");
  const filteredHolders = useMemo(
    () => filterPeople(holders, search, userType, role),
    [holders, search, userType, role],
  );
  const paging = usePaged(filteredHolders, `${selectedId}:${search}:${userType}:${role}`, PAGE);

  useEffect(() => {
    setSearch("");
    setUserType("");
    setRole("");
  }, [selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    const controller = new AbortController();
    setLoading(true);
    setError("");
    getExtensionUsers(selectedId, controller.signal)
      .then((result) => setHolders(result.holders))
      .catch((exc) => {
        if (!controller.signal.aborted) setError(exc instanceof ApiError ? exc.message : "Could not load members.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [selectedId]);

  return (
    <>
      <ExtensionSelect extensions={extensions} selectedId={selectedId} onSelect={onSelect} />
      {loading && <p className="mt-4 text-slate-500">Loading members…</p>}
      {error && <p role="alert" className="mt-4 rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      {!loading && !error && (
        <div className="mt-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="font-semibold">{holders.length} member{holders.length === 1 ? "" : "s"} {holders.length === 1 ? "has" : "have"} this extension</h3>
            <ExportButtons filename={`${selected?.name || "extension"}-holders`} columns={extensionHolderColumns} rows={filteredHolders} />
          </div>
          {holders.length === 0 ? (
            <p className="mt-2 text-slate-500">No member has this extension.</p>
          ) : (
            <>
              <EligibleFilters
                search={search}
                onSearch={setSearch}
                userType={userType}
                onUserType={setUserType}
                role={role}
                onRole={setRole}
                userTypes={uniqueLabels(holders, "user_type")}
                roles={uniqueLabels(holders, "role")}
              />
              <p className="mt-2 text-sm text-slate-500">{filteredHolders.length} of {holders.length} member{holders.length === 1 ? "" : "s"}</p>
              {filteredHolders.length === 0 ? (
                <p className="mt-2 text-slate-500">No members match this search.</p>
              ) : (
                <>
                  <MemberTable
                    rows={paging.slice}
                    extra={(person) => (
                      <td className="pr-3">{person.has_addon ? "Add-on" : "Included with user type"}</td>
                    )}
                  />
                  <PageControls page={paging.page} pages={paging.pages} onPage={paging.setPage} />
                </>
              )}
            </>
          )}
        </div>
      )}
    </>
  );
}

function AddTab({
  extensions,
  selected,
  onSelect,
  onChanged,
}: {
  extensions: PortalExtension[];
  selected: PortalExtension;
  onSelect: (id: string) => void;
  onChanged: (ext: PortalExtension) => void;
}) {
  const [eligible, setEligible] = useState<Person[]>([]);
  const [candidate, setCandidate] = useState<Person | null>(null);
  const [pending, setPending] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [eligibleSearch, setEligibleSearch] = useState("");
  const [eligibleType, setEligibleType] = useState("");
  const [eligibleRole, setEligibleRole] = useState("");
  const filteredEligible = useMemo(
    () => filterPeople(eligible, eligibleSearch, eligibleType, eligibleRole),
    [eligible, eligibleSearch, eligibleType, eligibleRole],
  );
  const eligiblePaging = usePaged(filteredEligible, `${selected.id}:add:${eligibleSearch}:${eligibleType}:${eligibleRole}`, PAGE);

  useEffect(() => {
    setCandidate(null);
    setNotice("");
    setEligibleSearch("");
    setEligibleType("");
    setEligibleRole("");
  }, [selected.id]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    getExtensionUsers(selected.id, controller.signal)
      .then((result) => setEligible(result.eligible))
      .catch((exc) => {
        if (!controller.signal.aborted) setError(exc instanceof ApiError ? exc.message : "Could not load members.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [selected.id]);

  async function onAssign() {
    if (!candidate) return;
    setPending(true);
    setError("");
    setNotice("");
    try {
      const result = await assignExtension(selected.id, candidate.username);
      setEligible(result.eligible);
      onChanged(result.extension);
      setCandidate(null);
      setNotice(result.message || `Added ${selected.name}.`);
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : "Could not add the license.");
      setCandidate(null);
    } finally {
      setPending(false);
    }
  }

  return (
    <>
      <ExtensionSelect extensions={extensions} selectedId={selected.id} onSelect={onSelect} />
      {loading && <p className="mt-4 text-slate-500">Loading eligible members…</p>}
      {error && <p role="alert" className="mt-4 rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      {notice && <p role="status" className="mt-4 rounded-md bg-emerald-50 px-3 py-2 text-emerald-800">{notice}</p>}
      {!loading && !error && (
        <div className="mt-4 rounded-lg border border-slate-200 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="font-semibold">Add {selected.name}</h3>
              <p className="mt-1 text-sm text-slate-500">
                {canAssign(selected) ? "Choose an eligible member to receive this add-on." : assignHint(selected)}
              </p>
            </div>
            <ExportButtons filename={`${selected.name}-eligible`} columns={personColumns} rows={filteredEligible} />
          </div>
          {!canAssign(selected) ? (
            <p className="mt-3 text-slate-500">{assignHint(selected)}</p>
          ) : eligible.length === 0 ? (
            <p className="mt-3 text-slate-500">No member has a user type and role that can receive this extension.</p>
          ) : (
            <>
              <EligibleFilters
                search={eligibleSearch}
                onSearch={setEligibleSearch}
                userType={eligibleType}
                onUserType={setEligibleType}
                role={eligibleRole}
                onRole={setEligibleRole}
                userTypes={uniqueLabels(eligible, "user_type")}
                roles={uniqueLabels(eligible, "role")}
              />
              <p className="mt-2 text-sm text-slate-500">{filteredEligible.length} of {eligible.length} eligible member{eligible.length === 1 ? "" : "s"}</p>
              {filteredEligible.length === 0 ? (
                <p className="mt-2 text-slate-500">No eligible members match this search.</p>
              ) : (
                <>
                  <Table className="mt-3 w-full text-left text-sm">
                    <thead className="text-slate-500">
                      <tr>
                        <th className="py-2 pr-3">Name</th>
                        <th className="pr-3">Username</th>
                        <th className="pr-3">User type</th>
                        <th className="pr-3">Role</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {eligiblePaging.slice.map((person) => (
                        <tr key={person.username} className="border-t border-slate-100">
                          <td className="py-2 pr-3">{person.full_name || person.username}</td>
                          <td className="pr-3 font-mono">{person.username}</td>
                          <td className="pr-3">{person.user_type}</td>
                          <td className="pr-3">{person.role}</td>
                          <td className="py-2 text-right">
                            <button type="button" disabled={pending} onClick={() => setCandidate(person)} className="font-semibold text-accent disabled:opacity-40">
                              Add
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </Table>
                  <PageControls page={eligiblePaging.page} pages={eligiblePaging.pages} onPage={eligiblePaging.setPage} />
                </>
              )}
            </>
          )}
        </div>
      )}
      {candidate && (
        <ConfirmDialog
          title="Add license"
          confirmLabel="Add license"
          pending={pending}
          onConfirm={() => void onAssign()}
          onCancel={() => { if (!pending) setCandidate(null); }}
        >
          <p>
            Add {selected.name} to <span className="font-mono">{candidate.username}</span>?
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}

function SwitchTab({
  extensions,
  selected,
  onSelect,
  onMoved,
}: {
  extensions: PortalExtension[];
  selected: PortalExtension;
  onSelect: (id: string) => void;
  onMoved: (ext: PortalExtension) => void;
}) {
  const [holders, setHolders] = useState<ExtensionHolder[]>([]);
  const [eligible, setEligible] = useState<Person[]>([]);
  const [source, setSource] = useState("");
  const [target, setTarget] = useState("");
  const [loading, setLoading] = useState(false);
  const [pending, setPending] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [holderSearch, setHolderSearch] = useState("");
  const [holderType, setHolderType] = useState("");
  const [holderRole, setHolderRole] = useState("");
  const [eligibleSearch, setEligibleSearch] = useState("");
  const [eligibleType, setEligibleType] = useState("");
  const [eligibleRole, setEligibleRole] = useState("");
  const filteredHolders = useMemo(
    () => filterPeople(holders, holderSearch, holderType, holderRole),
    [holders, holderSearch, holderType, holderRole],
  );
  const filteredEligible = useMemo(
    () => filterPeople(eligible, eligibleSearch, eligibleType, eligibleRole),
    [eligible, eligibleSearch, eligibleType, eligibleRole],
  );
  const left = usePaged(filteredHolders, `${selected.id}:holders:${holderSearch}:${holderType}:${holderRole}`, PAGE);
  const right = usePaged(filteredEligible, `${selected.id}:${eligibleSearch}:${eligibleType}:${eligibleRole}`, PAGE);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    setNotice("");
    setSource("");
    setTarget("");
    setHolderSearch("");
    setHolderType("");
    setHolderRole("");
    setEligibleSearch("");
    setEligibleType("");
    setEligibleRole("");
    getExtensionUsers(selected.id, controller.signal)
      .then((result) => {
        setHolders(result.holders);
        setEligible(result.eligible);
      })
      .catch((exc) => {
        if (!controller.signal.aborted) setError(exc instanceof ApiError ? exc.message : "Could not load members.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [selected.id]);

  useEffect(() => {
    if (source && !filteredHolders.some((person) => person.username === source)) setSource("");
  }, [filteredHolders, source]);

  useEffect(() => {
    if (target && !filteredEligible.some((person) => person.username === target)) setTarget("");
  }, [filteredEligible, target]);

  const sourcePerson = holders.find((item) => item.username === source) || null;
  const targetPerson = filteredEligible.find((item) => item.username === target) || null;
  const canMove = Boolean(selected.transferable && sourcePerson?.has_addon && targetPerson && !pending);

  async function onMove() {
    if (!sourcePerson || !targetPerson) return;
    setPending(true);
    setError("");
    setNotice("");
    try {
      const result = await transferExtension(selected.id, sourcePerson.username, targetPerson.username);
      setHolders(result.holders);
      setEligible(result.eligible);
      onMoved(result.extension);
      setSource("");
      setTarget("");
      setConfirming(false);
      setNotice(result.message || `Moved ${selected.name}.`);
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : "Could not move the extension.");
      setConfirming(false);
    } finally {
      setPending(false);
    }
  }

  return (
    <>
      <ExtensionSelect extensions={extensions} selectedId={selected.id} onSelect={onSelect} />
      {loading && <p className="mt-4 text-slate-500">Loading members…</p>}
      {error && <p role="alert" className="mt-4 rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      {notice && <p role="status" className="mt-4 rounded-md bg-emerald-50 px-3 py-2 text-emerald-800">{notice}</p>}
      {!loading && (
        <>
          <div className="mt-4 grid items-start gap-4 md:grid-cols-2">
            <div className="rounded-lg border border-slate-200 p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h3 className="font-semibold">Has this extension</h3>
                  <p className="mt-1 text-sm text-slate-500">
                    {holders.length === 0
                      ? "0 members"
                      : `${filteredHolders.length} of ${holders.length} member${holders.length === 1 ? "" : "s"}`}
                  </p>
                </div>
                <ExportButtons filename={`${selected.name}-holders`} columns={extensionHolderColumns} rows={filteredHolders} />
              </div>
              {holders.length === 0 ? (
                <p className="mt-3 text-slate-500">No member has this extension.</p>
              ) : (
                <>
                  <EligibleFilters
                    search={holderSearch}
                    onSearch={setHolderSearch}
                    userType={holderType}
                    onUserType={setHolderType}
                    role={holderRole}
                    onRole={setHolderRole}
                    userTypes={uniqueLabels(holders, "user_type")}
                    roles={uniqueLabels(holders, "role")}
                  />
                  {filteredHolders.length === 0 ? (
                    <p className="mt-3 text-slate-500">No members match this search.</p>
                  ) : (
                    <>
                      <PickTable
                        name="extension-source"
                        rows={left.slice}
                        selected={source}
                        onSelect={setSource}
                        selectable={(person) => person.has_addon}
                        marker={(person) => person.has_addon ? "Add-on" : "Included with user type"}
                      />
                      <PageControls page={left.page} pages={left.pages} onPage={left.setPage} />
                    </>
                  )}
                </>
              )}
            </div>
            <div className="rounded-lg border border-slate-200 p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h3 className="font-semibold">Eligible to receive it</h3>
                  <p className="mt-1 text-sm text-slate-500">
                    {eligible.length === 0
                      ? "0 members"
                      : `${filteredEligible.length} of ${eligible.length} member${eligible.length === 1 ? "" : "s"}`}
                  </p>
                </div>
                <ExportButtons filename={`${selected.name}-eligible`} columns={personColumns} rows={filteredEligible} />
              </div>
              {eligible.length === 0 ? (
                <p className="mt-3 text-slate-500">
                  {selected.transferable ? "No other member has a user type and role that can receive this extension." : "This extension cannot be assigned separately."}
                </p>
              ) : (
                <>
                  <EligibleFilters
                    search={eligibleSearch}
                    onSearch={setEligibleSearch}
                    userType={eligibleType}
                    onUserType={setEligibleType}
                    role={eligibleRole}
                    onRole={setEligibleRole}
                    userTypes={uniqueLabels(eligible, "user_type")}
                    roles={uniqueLabels(eligible, "role")}
                  />
                  {filteredEligible.length === 0 ? (
                    <p className="mt-3 text-slate-500">No eligible members match this search.</p>
                  ) : (
                    <>
                      <PickTable name="extension-target" rows={right.slice} selected={target} onSelect={setTarget} />
                      <PageControls page={right.page} pages={right.pages} onPage={right.setPage} />
                    </>
                  )}
                </>
              )}
            </div>
          </div>
          {selected.note && <p className="mt-3 text-sm text-slate-600">{selected.note}</p>}
          {sourcePerson && !sourcePerson.has_addon && (
            <p className="mt-3 text-sm text-slate-600">This member has the extension through their user type, so it cannot be moved.</p>
          )}
          <button type="button" className={`${buttonClass} mt-4`} disabled={!canMove} onClick={() => setConfirming(true)}>
            Move extension
          </button>
        </>
      )}
      {confirming && sourcePerson && targetPerson && (
        <ConfirmDialog
          title="Move extension"
          confirmLabel="Move extension"
          pending={pending}
          onConfirm={() => void onMove()}
          onCancel={() => { if (!pending) setConfirming(false); }}
        >
          <p>
            Move {selected.name} from <span className="font-mono">{sourcePerson.username}</span> to <span className="font-mono">{targetPerson.username}</span>?
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}

function MemberTable({ rows, extra }: { rows: ExtensionHolder[]; extra?: (person: ExtensionHolder) => ReactNode }) {
  return (
    <Table className="mt-3 w-full text-left text-sm">
      <thead className="text-slate-500">
        <tr>
          <th className="py-2 pr-3">Name</th>
          <th className="pr-3">Username</th>
          <th className="pr-3">User type</th>
          <th className="pr-3">Role</th>
          <th className="pr-3">License</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((person) => (
          <tr key={person.username} className="border-t border-slate-100">
            <td className="py-2 pr-3">{person.full_name || person.username}</td>
            <td className="pr-3 font-mono">{person.username}</td>
            <td className="pr-3">{person.user_type}</td>
            <td className="pr-3">{person.role}</td>
            {extra ? extra(person) : null}
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

function PickTable<T extends Person>({
  name,
  rows,
  selected,
  onSelect,
  selectable,
  marker,
}: {
  name: string;
  rows: T[];
  selected: string;
  onSelect: (username: string) => void;
  selectable?: (person: T) => boolean;
  marker?: (person: T) => string;
}) {
  return (
    <Table className="mt-3 w-full text-left text-sm">
      <thead className="text-slate-500">
        <tr>
          <th className="w-10 py-2 pr-3">Select</th>
          <th className="pr-3">Name</th>
          <th className="pr-3">Username</th>
          <th className="pr-3">User type</th>
          <th className="pr-3">Role</th>
          {marker && <th className="pr-3">License</th>}
        </tr>
      </thead>
      <tbody>
        {rows.map((person) => {
          const active = person.username === selected;
          const enabled = selectable ? selectable(person) : true;
          return (
            <tr
              key={person.username}
              className={`border-t border-slate-100 ${active ? "bg-sky-50" : ""} ${enabled ? "cursor-pointer" : "opacity-50"}`}
              onClick={() => { if (enabled) onSelect(person.username); }}
            >
              <td className="py-2 pr-3">
                <input
                  type="radio"
                  name={name}
                  checked={active}
                  disabled={!enabled}
                  aria-label={`Select ${person.full_name || person.username}`}
                  onChange={() => onSelect(person.username)}
                  onClick={(event) => event.stopPropagation()}
                />
              </td>
              <td className="pr-3 font-semibold">{person.full_name || person.username}</td>
              <td className="pr-3 font-mono">{person.username}</td>
              <td className="pr-3">{person.user_type}</td>
              <td className="pr-3">{person.role}</td>
              {marker && <td className="pr-3">{marker(person)}</td>}
            </tr>
          );
        })}
      </tbody>
    </Table>
  );
}
