import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError, searchAll } from "../api";
import { useSession } from "../App";
import { buttonClass, inputClass } from "./Connection";
import type { ContentGroup, Person } from "../types";

type FoundItem = { id: string; title: string; type: string; owner: string };

export function SearchPage() {
  const { session } = useSession();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const [draft, setDraft] = useState(q);
  const [people, setPeople] = useState<Person[]>([]);
  const [items, setItems] = useState<FoundItem[]>([]);
  const [groups, setGroups] = useState<ContentGroup[]>([]);
  const [truncated, setTruncated] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [searched, setSearched] = useState(false);

  useEffect(() => {
    setDraft(q);
  }, [q]);

  useEffect(() => {
    if (!q) {
      setPeople([]);
      setItems([]);
      setGroups([]);
      setTruncated(false);
      setSearched(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError("");
    searchAll(q, controller.signal)
      .then((result) => {
        setPeople(result.people || []);
        setItems(result.items || []);
        setGroups(result.groups || []);
        setTruncated(!!result.truncated);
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
  }, [q]);

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    setParams(text ? { q: text } : {});
  }

  return (
    <>
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="text-xl font-semibold">Search</h2>
        <p className="mt-2 text-slate-500">Search items, groups, and users. User search returns every match.</p>
        <form onSubmit={onSubmit} className="mt-4 flex flex-wrap items-end gap-3">
          <label className="grid min-w-64 flex-1 gap-1 text-sm font-semibold">
            Search
            <input required value={draft} placeholder="Title, owner, username, name, type, or role" onChange={(event) => setDraft(event.target.value)} className={inputClass} />
          </label>
          <button type="submit" className={buttonClass}>Search</button>
        </form>
      </section>
      {error && <p className="rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      {loading && <p className="text-slate-500">Searching…</p>}
      {truncated && <p className="text-sm text-slate-500">User results stopped early. Refine the search to narrow the list.</p>}
      {!loading && searched && (
        <>
          <ResultTable title="Users" count={people.length} empty={`No users match ${q}.`}>
            <table className="mt-3 w-full text-left text-sm">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-2 pr-3">Name</th>
                  <th className="pr-3">Username</th>
                  <th className="pr-3">Type</th>
                  <th className="pr-3">Role</th>
                  {session.can_manage && <th />}
                </tr>
              </thead>
              <tbody>
                {people.map((person) => (
                  <tr key={person.username} className="border-t border-slate-100">
                    <td className="py-2 pr-3">{person.full_name || person.username}</td>
                    <td className="pr-3 font-mono">{person.username}</td>
                    <td className="pr-3">{person.user_type}</td>
                    <td className="pr-3">{person.role}</td>
                    {session.can_manage && (
                      <td className="py-2 text-right">
                        <Link className="text-[#0079c1]" to={`/users/${encodeURIComponent(person.username)}`}>Change</Link>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </ResultTable>
          <ResultTable title="Items" count={items.length} empty={`No items match ${q}.`}>
            <table className="mt-3 w-full text-left text-sm">
              <thead className="text-slate-500">
                <tr><th className="py-2 pr-3">Title</th><th className="pr-3">Type</th><th>Owner</th></tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id} className="border-t border-slate-100">
                    <td className="py-2 pr-3">{item.title}</td>
                    <td className="pr-3">{item.type || "—"}</td>
                    <td className="font-mono">{item.owner || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ResultTable>
          <ResultTable title="Groups" count={groups.length} empty={`No groups match ${q}.`}>
            <table className="mt-3 w-full text-left text-sm">
              <thead className="text-slate-500">
                <tr><th className="py-2 pr-3">Title</th><th>Owner</th></tr>
              </thead>
              <tbody>
                {groups.map((group) => (
                  <tr key={group.id} className="border-t border-slate-100">
                    <td className="py-2 pr-3">{group.title}</td>
                    <td className="font-mono">{group.owner || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ResultTable>
        </>
      )}
    </>
  );
}

function ResultTable({ title, count, empty, children }: { title: string; count: number; empty: string; children: ReactNode }) {
  return (
    <section className="overflow-x-auto rounded-xl border border-slate-200 bg-white p-5">
      <h2 className="text-xl font-semibold">{title}</h2>
      <p className="mt-1 text-slate-500">{count} match{count === 1 ? "" : "es"}</p>
      {count ? children : <p className="mt-3 text-slate-500">{empty}</p>}
    </section>
  );
}
