import { Table } from "../Table";
import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { ApiError, getOwnership, moveOwnership } from "../api";
import { ExportButtons } from "../ExportButtons";
import { groupColumns, itemColumns } from "../exportColumns";
import { ConfirmDialog } from "./Confirm";
import { buttonClass, inputClass } from "./Connection";
import { formatDate } from "../dates";
import { GroupTitles, sharingLabel } from "../GroupTitles";
import { Paged } from "./paging";
import type { ContentGroup, ContentItem, OwnershipResult } from "../types";

export function OwnershipPage({ kind }: { kind: "items" | "groups" }) {
  const noun = kind === "items" ? "item" : "group";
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
    getOwnership(kind, owner, target, controller.signal)
      .then(setResult)
      .catch((exc) => {
        if (!controller.signal.aborted) setError(exc instanceof ApiError ? exc.message : "Could not load ownership.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [kind, owner, target]);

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
      const next = await moveOwnership(kind, owner, target, selected);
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
            {kind === "items" ? (
              <ExportButtons filename={`${result.owner.username}-items`} columns={itemColumns} rows={records as ContentItem[]} />
            ) : (
              <ExportButtons filename={`${result.owner.username}-groups`} columns={groupColumns} rows={records as ContentGroup[]} />
            )}
          </div>
          {records.length ? (
            <form onSubmit={askMove} className="mt-3">
              <Paged<ContentItem | { id: string; title: string }> items={records} resetKey={`${kind}:${owner}:${target}`}>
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
                            {kind === "items" && <><th>Type</th><th>Folder</th><th>Created</th><th>Last modified</th><th>Sharing</th><th>Groups</th></>}
                          </tr>
                        </thead>
                        <tbody>
                          {rows.map((record) => (
                            <tr key={record.id} className="border-t border-slate-100">
                              <td className="py-2">
                                <input type="checkbox" aria-label={record.title} checked={selected.includes(record.id)} onChange={() => toggle(record.id)} />
                              </td>
                              <td className="pr-3">{record.title}</td>
                              {kind === "items" && (
                                <>
                                  <td className="pr-3">{(record as ContentItem).type || "—"}</td>
                                  <td className="pr-3">{(record as ContentItem).folder || "Root"}</td>
                                  <td className="pr-3">{formatDate((record as ContentItem).created)}</td>
                                  <td className="pr-3">{formatDate((record as ContentItem).modified)}</td>
                                  <td className="pr-3">{sharingLabel((record as ContentItem).access)}</td>
                                  <td><GroupTitles groups={(record as ContentItem).groups} /></td>
                                </>
                              )}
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
