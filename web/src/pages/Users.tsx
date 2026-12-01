import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError, searchUser } from "../api";
import { useSession } from "../App";
import { buttonClass, inputClass } from "./Connection";
import type { ContentGroup, ContentItem, Person } from "../types";

export function UsersPage() {
  const { session } = useSession();
  const [params, setParams] = useSearchParams();
  const username = params.get("username") ?? "";
  const [draft, setDraft] = useState(username);
  const [person, setPerson] = useState<Person | null>(null);
  const [items, setItems] = useState<ContentItem[]>([]);
  const [groups, setGroups] = useState<ContentGroup[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [searched, setSearched] = useState(false);

  useEffect(() => {
    setDraft(username);
  }, [username]);

  useEffect(() => {
    if (!username) {
      setPerson(null);
      setItems([]);
      setGroups([]);
      setSearched(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError("");
    searchUser(username, controller.signal)
      .then((result) => {
        setPerson(result.person);
        setItems(result.items);
        setGroups(result.groups);
        setSearched(true);
      })
      .catch((exc) => {
        if (controller.signal.aborted) return;
        setError(exc instanceof ApiError ? exc.message : "Could not search.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [username]);

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    setParams(draft.trim() ? { username: draft.trim() } : {});
  }

  return (
    <>
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="text-xl font-semibold">Find a user</h2>
        <p className="mt-2 text-slate-500">Enter a username to see the items and groups that member owns.</p>
        <form onSubmit={onSubmit} className="mt-4 flex flex-wrap items-end gap-3">
          <label className="grid min-w-64 flex-1 gap-1 text-sm font-semibold">
            Username
            <input required value={draft} placeholder="username" onChange={(event) => setDraft(event.target.value)} className={inputClass} />
          </label>
          <button type="submit" className={buttonClass}>Search</button>
        </form>
      </section>
      {error && <p className="rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      {loading && <p className="text-slate-500">Looking up {username}…</p>}
      {!loading && searched && !person && <p className="rounded-xl border border-slate-200 bg-white p-5 text-slate-500">No member named {username}.</p>}
      {!loading && person && (
        <>
          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <h2 className="text-xl font-semibold">{person.full_name || person.username}</h2>
            <p className="mt-1 font-mono text-sm text-slate-500">{person.username}</p>
            <p className="mt-3 flex flex-wrap gap-2">
              <span className="rounded-full bg-sky-100 px-2 py-1 text-sm text-sky-900">{person.user_type}</span>
              <span className="rounded-full bg-slate-100 px-2 py-1 text-sm">{person.role}</span>
            </p>
            {session.can_manage && (
              <p className="mt-3">
                <Link className="text-[#0079c1]" to={`/users/${encodeURIComponent(person.username)}`}>Change type or role</Link>
              </p>
            )}
          </section>
          <div className="grid gap-5 lg:grid-cols-[1.4fr_0.8fr]">
            <RecordCard title="Items" count={items.length} noun="item" empty="This member owns no items.">
              <table className="mt-3 w-full text-left text-sm">
                <thead className="text-slate-500">
                  <tr><th className="py-2">Title</th><th>Type</th><th>Folder</th></tr>
                </thead>
                <tbody>
                  {items.map((item) => (
                    <tr key={item.id} className="border-t border-slate-100">
                      <td className="py-2 pr-3">{item.title}</td>
                      <td className="pr-3">{item.type || "—"}</td>
                      <td>{item.folder || "Root"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </RecordCard>
            <RecordCard title="Groups" count={groups.length} noun="group" empty="This member owns no groups.">
              <table className="mt-3 w-full text-left text-sm">
                <thead className="text-slate-500"><tr><th className="py-2">Title</th></tr></thead>
                <tbody>
                  {groups.map((group) => (
                    <tr key={group.id} className="border-t border-slate-100"><td className="py-2">{group.title}</td></tr>
                  ))}
                </tbody>
              </table>
            </RecordCard>
          </div>
        </>
      )}
    </>
  );
}

function RecordCard({ title, count, noun, empty, children }: { title: string; count: number; noun: string; empty: string; children: ReactNode }) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5">
      <h2 className="text-xl font-semibold">{title}</h2>
      <p className="mt-1 text-slate-500">{count} {noun}{count === 1 ? "" : "s"}</p>
      {count ? children : <p className="mt-3 text-slate-500">{empty}</p>}
    </section>
  );
}
