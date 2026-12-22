import { Table } from "../Table";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { ApiError, getItemRecipients, getOwnership, moveOwnership, rollbackOwnership } from "../api";
import { useSession } from "../App";
import { ExportButtons } from "../ExportButtons";
import { groupColumns, itemColumns } from "../exportColumns";
import { ConfirmDialog, DestinationDialog, RecipientPickerDialog } from "./Confirm";
import { buttonClass, inputClass } from "./Connection";
import { formatDate } from "../dates";
import { GroupTitles, sharingLabel } from "../GroupTitles";
import { Paged } from "./paging";
import { itemReassignSteps, splitItemsByGroups, stepProgress, type ItemReassignStep } from "./reassignFlow";
import { PeopleTable, SearchPanel } from "./Users";
import type { ContentGroup, ContentItem, ItemRecipients, OwnershipResult, Person } from "../types";

function personMatches(person: Person, text: string) {
  const needle = text.trim().toLowerCase();
  if (!needle) return true;
  return [person.full_name, person.username, person.id, person.user_type, person.user_type_id, person.role, person.role_id]
    .some((value) => String(value || "").toLowerCase().includes(needle));
}

export function OwnershipPage({ kind }: { kind: "items" | "groups" }) {
  if (kind === "items") return <ItemOwnershipPage />;
  return <GroupOwnershipPage />;
}

function ItemOwnershipPage() {
  const { session, people, peopleLoading, peopleError } = useSession();
  const dummyUsername = session.dummy_username || "dummy";
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const owner = params.get("owner") ?? "";
  const [draft, setDraft] = useState(q);
  const [chosen, setChosen] = useState<Person | null>(null);
  const [result, setResult] = useState<OwnershipResult | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmRollback, setConfirmRollback] = useState(false);
  const [pickKind, setPickKind] = useState<"manager" | "member" | null>(null);
  const [recipients, setRecipients] = useState<ItemRecipients | null>(null);
  const [recipientsLoading, setRecipientsLoading] = useState(false);
  const [mode, setMode] = useState<"transfer" | "rollback">("transfer");
  const [flowSteps, setFlowSteps] = useState<ItemReassignStep[]>([]);
  const [flowIndex, setFlowIndex] = useState(0);
  const [flowMessages, setFlowMessages] = useState<string[]>([]);
  const matches = useMemo(() => people.filter((person) => personMatches(person, q)), [people, q]);
  const showChoices = !!q && !owner;
  const ownerPerson = result?.owner || chosen || people.find((person) => person.username.toLowerCase() === owner.toLowerCase()) || null;
  const records = (result?.records ?? []) as ContentItem[];
  const selectedKey = selected.join("|");
  const groupedSelected = useMemo(
    () => splitItemsByGroups((result?.records ?? []) as ContentItem[], selectedKey ? selectedKey.split("|") : []).withGroups,
    [result?.records, selectedKey],
  );
  const currentStep = flowSteps[flowIndex] || null;
  const confirmMove = currentStep !== null && pickKind === null;

  useEffect(() => {
    setDraft(q);
  }, [q]);

  useEffect(() => {
    if (owner || !q || matches.length !== 1) return;
    choose(matches[0]);
  }, [q, owner, matches]);

  useEffect(() => {
    setSelected([]);
    setNotice("");
    setError("");
    setConfirmRollback(false);
    setMode("transfer");
    if (!owner) {
      setChosen(null);
      setResult(null);
      return;
    }
    setChosen((current) => current?.username.toLowerCase() === owner.toLowerCase()
      ? current
      : people.find((person) => person.username.toLowerCase() === owner.toLowerCase()) || current);
    const controller = new AbortController();
    setLoading(true);
    getOwnership("items", owner, undefined, controller.signal)
      .then((next) => {
        setResult(next);
        if (next.owner) setChosen(next.owner);
      })
      .catch((exc) => {
        if (!controller.signal.aborted) setError(exc instanceof ApiError ? exc.message : "Could not load ownership.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [owner]);

  const recipientIds = useMemo(() => {
    if (currentStep?.key === "grouped") return currentStep.ids;
    return groupedSelected;
  }, [currentStep, groupedSelected]);

  useEffect(() => {
    setPickKind(null);
    setFlowSteps([]);
    setFlowIndex(0);
    setFlowMessages([]);
  }, [mode, owner]);

  useEffect(() => {
    if (!owner || mode !== "transfer" || recipientIds.length === 0) {
      setRecipients(null);
      setRecipientsLoading(false);
      return;
    }
    const controller = new AbortController();
    setRecipientsLoading(true);
    getItemRecipients(owner, recipientIds, controller.signal)
      .then(setRecipients)
      .catch(() => {
        if (!controller.signal.aborted) setRecipients(null);
      })
      .finally(() => {
        if (!controller.signal.aborted) setRecipientsLoading(false);
      });
    return () => controller.abort();
  }, [owner, mode, recipientIds]);

  function onSearch(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    setParams(text ? { q: text } : {});
  }

  function choose(person: Person) {
    setChosen(person);
    setResult(null);
    setSelected([]);
    setNotice("");
    setError("");
    setParams(q ? { q, owner: person.username } : { owner: person.username });
  }

  function toggle(id: string) {
    setSelected((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id]));
  }

  function askMove(event: FormEvent) {
    event.preventDefault();
    if (mode === "rollback") {
      if (rollbackableSelected.length === 0) return;
      setConfirmRollback(true);
      return;
    }
    if (selected.length === 0) return;
    const steps = itemReassignSteps(records, selected);
    if (!steps.length) return;
    setError("");
    setNotice("");
    setFlowMessages([]);
    setFlowSteps(steps);
    setFlowIndex(0);
    setPickKind(null);
  }

  function askCoRecipient(kind: "manager" | "member") {
    if (groupedSelected.length === 0) return;
    const remaining = selected.filter((id) => !groupedSelected.includes(id));
    const steps: ItemReassignStep[] = [
      { key: "grouped", ids: groupedSelected, label: `${groupedSelected.length} item${groupedSelected.length === 1 ? "" : "s"} shared to a group` },
      ...itemReassignSteps(records, remaining),
    ];
    setError("");
    setNotice("");
    setFlowMessages([]);
    setFlowSteps(steps);
    setFlowIndex(0);
    setPickKind(kind);
  }

  function finishFlow(messages: string[], failed: boolean) {
    setFlowSteps([]);
    setFlowIndex(0);
    setFlowMessages([]);
    setPickKind(null);
    setSelected([]);
    if (failed) setError(messages.filter(Boolean).join(" ") || "Could not move the selection.");
    else if (messages.length) setNotice(messages.join(" "));
  }

  async function onMove(target: string) {
    const nextOwner = target.trim();
    const step = flowSteps[flowIndex];
    if (!owner || !nextOwner || !step) return;
    setPending(true);
    setError("");
    setNotice("");
    try {
      const next = await moveOwnership("items", owner, nextOwner, step.ids);
      setResult(next);
      const messages = [...flowMessages, next.message || `Moved ${step.label}.`].filter(Boolean);
      if (!next.ok) {
        finishFlow(messages, true);
        return;
      }
      const remainingIds = new Set(selected.filter((id) => !step.ids.includes(id)));
      setSelected([...remainingIds]);
      if (flowIndex + 1 < flowSteps.length) {
        setFlowMessages(messages);
        setFlowIndex(flowIndex + 1);
        setPickKind(null);
        return;
      }
      finishFlow(messages, false);
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : "Could not move the selection.");
      setFlowSteps([]);
      setFlowIndex(0);
      setFlowMessages([]);
      setPickKind(null);
    } finally {
      setPending(false);
    }
  }

  const groupNames = (recipients?.groups || []).map((group) => group.title).join(", ");
  const canUseCoManager = mode === "transfer" && groupedSelected.length > 0 && (recipients?.managers.length || 0) > 0;
  const canUseCoMember = mode === "transfer" && groupedSelected.length > 0 && !canUseCoManager && (recipients?.members.length || 0) > 0;
  const stepPrefix = stepProgress(flowIndex, flowSteps.length);
  const stepUsesGroups = currentStep?.key === "grouped";
  const dialogManagers = stepUsesGroups ? recipients?.managers : undefined;
  const dialogMembers = stepUsesGroups ? recipients?.members : undefined;
  const rollbackableSelected = selected.filter((id) => records.some((record) => record.id === id && record.rollback));
  const rollbackTargets = [...new Set(records.filter((record) => rollbackableSelected.includes(record.id)).map((record) => record.rollback?.old_owner).filter(Boolean))] as string[];

  async function onRollback() {
    if (!owner || rollbackableSelected.length === 0) return;
    setPending(true);
    setError("");
    setNotice("");
    try {
      const next = await rollbackOwnership(owner, rollbackableSelected);
      setResult(next);
      setSelected([]);
      if (next.ok) setNotice(next.message || "Rolled back.");
      else setError(next.message || "Could not roll back the selection.");
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : "Could not roll back the selection.");
    } finally {
      setPending(false);
      setConfirmRollback(false);
    }
  }

  return (
    <>
      <SearchPanel
        title="Transfer item ownership"
        text="Search for the current owner, choose that member, then select items to move."
        draft={draft}
        onDraft={setDraft}
        onSubmit={onSearch}
      />
      {peopleError && <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-red-800">{peopleError}</p>}
      {error && <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      {notice && <p role="status" className="rounded-md bg-green-50 px-3 py-2 text-green-800">{notice}</p>}
      {!q && !owner && <div className="empty-state"><h3>Start with the current owner</h3><p>Search by name, username, ID, user type, or role, then choose the member whose items you want to reassign.</p></div>}
      {peopleLoading && people.length === 0 && <p className="text-slate-500">Loading members…</p>}
      {showChoices && !peopleLoading && matches.length === 0 && <p className="panel text-slate-500">No members match {q}.</p>}
      {showChoices && matches.length > 0 && (
        <PeopleTable
          people={matches}
          resetKey={q}
          canManage={false}
          onChoose={choose}
          subtitle={`${matches.length} of ${people.length} members · 20 per page`}
        />
      )}
      {owner && (
        <>
          {q && matches.length > 1 && (
            <p>
              <button type="button" className="text-accent" onClick={() => setParams({ q })}>Back to {matches.length} matches</button>
            </p>
          )}
          {!loading && result && !result.owner && result.owner_query && !ownerPerson && <p className="panel text-slate-500">No member named {result.owner_query}.</p>}
          {ownerPerson && (
            <section className="panel">
              <h2 className="text-xl font-semibold">{ownerPerson.full_name || ownerPerson.username}</h2>
              <p className="mt-1 font-mono text-sm text-slate-500">{ownerPerson.username}</p>
              <p className="mt-2 text-slate-600">
                {mode === "rollback"
                  ? "Rollback uses the folder name {old owner}_{old folder}_{date} to return items to the original member."
                  : "Items this member owns. Select items to move to another owner. Each item, including items in Root, is placed in a folder named {old owner}_{folder}_{date} on the new owner. The folder is created if it does not exist."}
              </p>
              <div className="mt-4 flex gap-2" role="tablist" aria-label="Ownership action">
                {(["transfer", "rollback"] as const).map((tab) => (
                  <button
                    key={tab}
                    type="button"
                    role="tab"
                    aria-selected={mode === tab}
                    onClick={() => { setMode(tab); setSelected([]); }}
                    className={`rounded-md px-3 py-1.5 text-sm font-semibold ${mode === tab ? "bg-accent text-white" : "bg-slate-100 text-slate-700"}`}
                  >
                    {tab === "transfer" ? "Transfer" : "Rollback"}
                  </button>
                ))}
              </div>
              <form onSubmit={askMove} className="mt-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <p className="text-slate-500">{loading && records.length === 0 ? "Loading items…" : `${records.length} item${records.length === 1 ? "" : "s"}`}</p>
                  <ExportButtons filename={`${ownerPerson.username}-items`} columns={itemColumns} rows={records} />
                </div>
                {loading && records.length === 0 && <p className="mt-3 text-slate-500">Loading items…</p>}
                {!loading && records.length === 0 && <p className="mt-3 text-slate-500">This member has no items to move.</p>}
                {records.length > 0 && (
                  <Paged items={records} resetKey={`items:${owner}:${mode}`}>
                    {(rows) => {
                      const pageIds = rows.filter((record) => mode === "transfer" || record.rollback).map((record) => record.id);
                      const pageSelected = pageIds.length > 0 && pageIds.every((id) => selected.includes(id));
                      return (
                        <div className="mt-3 overflow-x-auto">
                          <Table className="w-full text-left text-sm">
                            <thead className="text-slate-500">
                              <tr>
                                <th className="w-10 py-2">
                                  <input
                                    type="checkbox"
                                    aria-label="Select page"
                                    checked={pageSelected}
                                    onChange={() => setSelected((current) => pageSelected ? current.filter((id) => !pageIds.includes(id)) : [...new Set([...current, ...pageIds])])}
                                  />
                                </th>
                                <th>Title</th>
                                <th>Type</th>
                                <th>Folder</th>
                                {mode === "rollback" && <th>Original owner</th>}
                                <th>Created</th>
                                <th>Last modified</th>
                                <th>Sharing</th>
                                <th>Groups</th>
                              </tr>
                            </thead>
                            <tbody>
                              {rows.map((record) => {
                                const canRollback = Boolean(record.rollback);
                                const enabled = mode === "transfer" || canRollback;
                                return (
                                <tr key={record.id} className={`border-t border-slate-100 ${enabled ? "" : "opacity-50"}`}>
                                  <td className="py-2">
                                    <input type="checkbox" aria-label={record.title} disabled={!enabled} checked={selected.includes(record.id)} onChange={() => toggle(record.id)} />
                                  </td>
                                  <td className="pr-3">{record.title}</td>
                                  <td className="pr-3">{record.type || "—"}</td>
                                  <td className="pr-3">{record.folder || "Root"}</td>
                                  {mode === "rollback" && (
                                    <td className="pr-3 font-mono">{record.rollback ? `${record.rollback.old_owner} → ${record.rollback.old_folder}` : "—"}</td>
                                  )}
                                  <td className="pr-3">{formatDate(record.created)}</td>
                                  <td className="pr-3">{formatDate(record.modified)}</td>
                                  <td className="pr-3">{sharingLabel(record.access)}</td>
                                  <td><GroupTitles groups={record.groups} /></td>
                                </tr>
                                );
                              })}
                            </tbody>
                          </Table>
                        </div>
                      );
                    }}
                  </Paged>
                )}
                {records.length > 0 && mode === "transfer" && (
                  <div className="mt-4 flex flex-wrap gap-2">
                    <button type="submit" disabled={pending || selected.length === 0} className={buttonClass}>
                      {pending ? "Moving…" : "Move selected items"}
                    </button>
                    {selected.length > 0 && groupedSelected.length > 0 && recipientsLoading && (
                      <p className="self-center text-sm text-slate-500">Checking group membership…</p>
                    )}
                    {canUseCoManager && (
                      <button type="button" disabled={pending} onClick={() => askCoRecipient("manager")} className={buttonClass}>
                        Move group-shared items to co-manager
                      </button>
                    )}
                    {canUseCoMember && (
                      <button type="button" disabled={pending} onClick={() => askCoRecipient("member")} className={buttonClass}>
                        Move group-shared items to co-member
                      </button>
                    )}
                  </div>
                )}
                {records.length > 0 && mode === "rollback" && (
                  <div className="mt-4">
                    <button type="submit" disabled={pending || rollbackableSelected.length === 0} className={buttonClass}>
                      {pending ? "Rolling back…" : "Roll back selected items"}
                    </button>
                  </div>
                )}
              </form>
            </section>
          )}
        </>
      )}
      {confirmMove && ownerPerson && currentStep && (
        <DestinationDialog
          title={stepUsesGroups ? "Move group-shared items" : "Move items"}
          dummyUsername={dummyUsername}
          pending={pending}
          confirmLabel={`Move ${currentStep.label}`}
          managers={dialogManagers}
          members={dialogMembers}
          groupNames={stepUsesGroups ? groupNames || undefined : undefined}
          excludeUsername={ownerPerson.username}
          onConfirm={(target) => void onMove(target)}
          onCancel={() => {
            if (!pending) {
              setFlowSteps([]);
              setFlowIndex(0);
              setFlowMessages([]);
            }
          }}
          description={
            <p>
              {stepPrefix}
              Move {currentStep.label} from <span className="font-mono">{ownerPerson.username}</span>
              {stepUsesGroups
                ? ". Choose a co-manager, group member, the dummy user, or another user."
                : ". Choose the dummy user or a new user."}
              {flowSteps.length > 1 && flowIndex === 0 ? " Items with no group are moved in the next step." : ""}
            </p>
          }
        />
      )}
      {pickKind && ownerPerson && currentStep?.key === "grouped" && (
        <RecipientPickerDialog
          title={pickKind === "manager" ? "Move items to a co-manager" : "Move items to a co-member"}
          people={pickKind === "manager" ? recipients?.managers || [] : recipients?.members || []}
          pending={pending}
          confirmLabel={pickKind === "manager" ? "Move to co-manager" : "Move to co-member"}
          onConfirm={(target) => void onMove(target)}
          onCancel={() => {
            if (!pending) {
              setPickKind(null);
              setFlowSteps([]);
              setFlowIndex(0);
              setFlowMessages([]);
            }
          }}
          description={
            <p>
              {stepPrefix}
              Group membership stays the same. Move {currentStep.label} from <span className="font-mono">{ownerPerson.username}</span>
              {groupNames ? <> in {groupNames}</> : null} to another {pickKind === "manager" ? "manager" : "member"} of the group.
              {flowSteps.length > 1 ? " Items with no group are moved in the next step." : ""}
            </p>
          }
        />
      )}
      {confirmRollback && ownerPerson && (
        <ConfirmDialog
          title="Roll back items"
          confirmLabel="Roll back selected items"
          pending={pending}
          onConfirm={() => void onRollback()}
          onCancel={() => { if (!pending) setConfirmRollback(false); }}
        >
          <p>
            Return {rollbackableSelected.length} item{rollbackableSelected.length === 1 ? "" : "s"} from <span className="font-mono">{ownerPerson.username}</span> to <span className="font-mono">{rollbackTargets.join(", ")}</span>?
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}

function GroupOwnershipPage() {
  const noun = "group";
  const [params, setParams] = useSearchParams();
  const owner = params.get("owner") ?? "";
  const target = params.get("target") ?? "";
  const [oldUser, setOldUser] = useState(owner);
  const [newUser, setNewUser] = useState(target);
  const [result, setResult] = useState<OwnershipResult | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmMove, setConfirmMove] = useState(false);

  useEffect(() => {
    setOldUser(owner);
    setNewUser(target);
    setSelected([]);
    setNotice("");
    setError("");
    if (!owner || !target) {
      setResult(null);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError("");
    getOwnership("groups", owner, target, controller.signal)
      .then(setResult)
      .catch((exc) => {
        if (!controller.signal.aborted) setError(exc instanceof ApiError ? exc.message : "Could not load ownership.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [owner, target]);

  function onSearch(event: FormEvent) {
    event.preventDefault();
    setParams({ owner: oldUser.trim(), target: newUser.trim() });
  }

  function toggle(id: string) {
    setSelected((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id]));
  }

  function askMove(event: FormEvent) {
    event.preventDefault();
    if (selected.length === 0) return;
    setConfirmMove(true);
  }

  async function onMove() {
    setPending(true);
    setError("");
    setNotice("");
    try {
      const next = await moveOwnership("groups", owner, target, selected);
      setResult(next);
      setSelected([]);
      if (next.ok) setNotice(next.message || "Moved.");
      else setError(next.message || "Could not move the selection.");
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : "Could not move the selection.");
    } finally {
      setPending(false);
      setConfirmMove(false);
    }
  }

  const records = result?.records ?? [];

  return (
    <>
      <section className="panel">
        <h2 className="text-xl font-semibold">Transfer {noun} ownership</h2>
        <p className="mt-2 text-slate-500">Enter the username that owns the {noun}s and the username that should receive them.</p>
        <form onSubmit={onSearch} className="mt-4 flex flex-wrap items-end gap-3">
          <label className="grid min-w-0 basis-52 flex-1 gap-1 text-sm font-semibold">
            Current owner
            <input required value={oldUser} placeholder="username" onChange={(event) => setOldUser(event.target.value)} className={inputClass} />
          </label>
          <label className="grid min-w-0 basis-52 flex-1 gap-1 text-sm font-semibold">
            New owner
            <input required value={newUser} placeholder="username" onChange={(event) => setNewUser(event.target.value)} className={inputClass} />
          </label>
          <button type="submit" className={buttonClass}>Show {noun}s</button>
        </form>
      </section>
      {error && <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      {notice && <p role="status" className="rounded-md bg-green-50 px-3 py-2 text-green-800">{notice}</p>}
      {loading && <p className="text-slate-500">Loading {noun}s…</p>}
      {!loading && result && !result.owner && result.owner_query && <p className="panel text-slate-500">No member named {result.owner_query}.</p>}
      {!loading && result && !result.target && result.target_query && !result.same_user && <p className="panel text-slate-500">No member named {result.target_query}.</p>}
      {!loading && result?.same_user && <p className="panel text-slate-500">The new user must be different from the old user.</p>}
      {!loading && result?.owner && result.target && (
        <section className="panel">
          <h2 className="text-xl font-semibold">{result.owner.full_name || result.owner.username}</h2>
          <p className="mt-2 text-slate-600">
            Move {noun}s from <span className="font-mono">{result.owner.username}</span> to {result.target.full_name || result.target.username} (<span className="font-mono">{result.target.username}</span>).
          </p>
          <div className="mt-1 flex flex-wrap items-center justify-between gap-3">
            <p className="text-slate-500">{records.length} {noun}{records.length === 1 ? "" : "s"}</p>
            <ExportButtons filename={`${result.owner.username}-groups`} columns={groupColumns} rows={records as ContentGroup[]} />
          </div>
          {records.length ? (
            <form onSubmit={askMove} className="mt-3">
              <Paged<ContentItem | { id: string; title: string }> items={records} resetKey={`groups:${owner}:${target}`}>
                {(rows) => {
                  const pageIds = rows.map((record) => record.id);
                  const pageSelected = pageIds.length > 0 && pageIds.every((id) => selected.includes(id));
                  return (
              <div className="overflow-x-auto">
                      <Table className="w-full text-left text-sm">
                  <thead className="text-slate-500">
                    <tr>
                      <th className="w-10 py-2">
                        <input
                          type="checkbox"
                                aria-label="Select page"
                                checked={pageSelected}
                                onChange={() => setSelected((current) => pageSelected ? current.filter((id) => !pageIds.includes(id)) : [...new Set([...current, ...pageIds])])}
                        />
                      </th>
                      <th>Title</th>
                    </tr>
                  </thead>
                  <tbody>
                          {rows.map((record) => (
                      <tr key={record.id} className="border-t border-slate-100">
                        <td className="py-2">
                          <input type="checkbox" aria-label={record.title} checked={selected.includes(record.id)} onChange={() => toggle(record.id)} />
                        </td>
                        <td className="pr-3">{record.title}</td>
                      </tr>
                    ))}
                  </tbody>
                      </Table>
              </div>
                  );
                }}
              </Paged>
              <button type="submit" disabled={pending || selected.length === 0} className={`${buttonClass} mt-4`}>
                {pending ? "Moving…" : `Move selected ${noun}s`}
              </button>
            </form>
          ) : (
            <p className="mt-3 text-slate-500">This member has no {noun}s to move.</p>
          )}
        </section>
      )}
      {confirmMove && result?.owner && result.target && (
        <ConfirmDialog
          title={`Move ${noun}s`}
          confirmLabel={`Move selected ${noun}s`}
          pending={pending}
          onConfirm={() => void onMove()}
          onCancel={() => { if (!pending) setConfirmMove(false); }}
        >
          <p>
            Move {selected.length} {noun}{selected.length === 1 ? "" : "s"} from <span className="font-mono">{result.owner.username}</span> to <span className="font-mono">{result.target.username}</span>?
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}
