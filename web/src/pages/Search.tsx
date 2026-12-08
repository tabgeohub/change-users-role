import { Table } from "../Table";
import { useEffect, useState, type FormEvent } from "react";
import { Link, NavLink, useSearchParams } from "react-router-dom";
import { ApiError, searchAll } from "../api";
import { useSession } from "../App";
import { ExportButtons } from "../ExportButtons";
import { groupColumns, itemColumns, personColumns } from "../exportColumns";
import { buttonClass, inputClass } from "./Connection";
import { Paged } from "./paging";
import { formatDate } from "../dates";
import { GroupTitles, sharingLabel } from "../GroupTitles";
import type { ContentGroup, Person } from "../types";

type Kind = "users" | "items" | "groups";
type FoundItem = { id: string; title: string; type: string; owner: string; created: number | null; modified: number | null; access: string; groups: string[] };

const copy: Record<Kind, { title: string; text: string; placeholder: string; empty: string }> = {
  users: {
    title: "Search users",
    text: "Search every matching member. Results are shown 20 at a time.",
    placeholder: "Username, name, id, user type, or role",
    empty: "No users match",
  },
  items: {
    title: "Search items",
    text: "Search items by title, type, tag, or owner. Results are shown 20 at a time.",
    placeholder: "Title, type, tag, or owner",
    empty: "No items match",
  },
  groups: {
    title: "Search groups",
    text: "Search groups by title or owner. Results are shown 20 at a time.",
    placeholder: "Title or owner",
    empty: "No groups match",
  },
};

export function SearchPage({ kind }: { kind: Kind }) {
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
  const details = copy[kind];

  useEffect(() => {
    setDraft(q);
  }, [q]);

  useEffect(() => {
    setPeople([]);
    setItems([]);
    setGroups([]);
    setTruncated(false);
    setSearched(false);
    setError("");
    if (!q) return;
    const controller = new AbortController();
    setLoading(true);
    searchAll(q, kind, controller.signal)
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
  }, [q, kind]);

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    setParams(text ? { q: text } : {});
  }

  const count = kind === "users" ? people.length : kind === "items" ? items.length : groups.length;

  return (
    <>
      <section className="panel">
        <div className="flex flex-wrap gap-2">
          <KindLink to={kindPath("/search/items", q)} label="Search items" />
          <KindLink to={kindPath("/search/groups", q)} label="Search groups" />
        </div>
        <h2 className="mt-4 text-xl font-semibold">{details.title}</h2>
        <p className="mt-2 text-slate-500">{details.text}</p>
        <form onSubmit={onSubmit} className="mt-4 flex flex-wrap items-end gap-3">
          <label className="grid min-w-0 basis-64 flex-1 gap-1 text-sm font-semibold">
            Search
            <input required value={draft} placeholder={details.placeholder} onChange={(event) => setDraft(event.target.value)} className={inputClass} />
          </label>
          <button type="submit" className={buttonClass}>Search</button>
        </form>
      </section>
      {!q && <div className="empty-state"><h3>Find the content you need</h3><p>Enter a search above to explore your organization’s {kind}. Matching records and ownership details will appear here.</p></div>}
      {error && <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      {loading && <p className="text-slate-500">Searching…</p>}
      {truncated && <p className="text-sm text-slate-500">User results stopped early. Refine the search to narrow the list.</p>}
      {!loading && searched && (
        <section className="overflow-x-auto panel">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-xl font-semibold">{count} match{count === 1 ? "" : "es"}</h2>
            {kind === "users" && <ExportButtons filename={`search-users-${q}`} columns={personColumns} rows={people} />}
            {kind === "items" && <ExportButtons filename={`search-items-${q}`} columns={itemColumns} rows={items} />}
            {kind === "groups" && <ExportButtons filename={`search-groups-${q}`} columns={groupColumns} rows={groups} />}
          </div>
          {count === 0 ? (
            <p className="mt-3 text-slate-500">{details.empty} {q}.</p>
          ) : kind === "users" ? (
            <Paged items={people} resetKey={`${kind}:${q}`}>
              {(rows) => (
                <Table className="mt-3 w-full text-left text-sm">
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
                    {rows.map((person) => (
                      <tr key={person.username} className="border-t border-slate-100">
                        <td className="py-2 pr-3">{person.full_name || person.username}</td>
                        <td className="pr-3 font-mono">{person.username}</td>
                        <td className="pr-3">{person.user_type}</td>
                        <td className="pr-3">{person.role}</td>
                        {session.can_manage && (
                          <td className="py-2 text-right">
                            <Link className="text-accent" to={`/users/${encodeURIComponent(person.username)}`}>Change</Link>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </Table>
              )}
            </Paged>
          ) : kind === "items" ? (
            <Paged items={items} resetKey={`${kind}:${q}`}>
              {(rows) => (
                <Table className="mt-3 w-full text-left text-sm">
                  <thead className="text-slate-500">
                    <tr><th className="py-2 pr-3">Title</th><th className="pr-3">Type</th><th className="pr-3">Owner</th><th className="pr-3">Created</th><th className="pr-3">Last modified</th><th className="pr-3">Sharing</th><th>Groups</th></tr>
                  </thead>
                  <tbody>
                    {rows.map((item) => (
                      <tr key={item.id} className="border-t border-slate-100">
                        <td className="py-2 pr-3">{item.title}</td>
                        <td className="pr-3">{item.type || "—"}</td>
                        <td className="pr-3 font-mono">{item.owner || "—"}</td>
                        <td className="pr-3">{formatDate(item.created)}</td>
                        <td className="pr-3">{formatDate(item.modified)}</td>
                        <td className="pr-3">{sharingLabel(item.access)}</td>
                        <td><GroupTitles groups={item.groups} /></td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              )}
            </Paged>
          ) : (
            <Paged items={groups} resetKey={`${kind}:${q}`}>
              {(rows) => (
                <Table className="mt-3 w-full text-left text-sm">
                  <thead className="text-slate-500">
                    <tr><th className="py-2 pr-3">Title</th><th>Owner</th></tr>
                  </thead>
                  <tbody>
                    {rows.map((group) => (
                      <tr key={group.id} className="border-t border-slate-100">
                        <td className="py-2 pr-3">{group.title}</td>
                        <td className="font-mono">{group.owner || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              )}
            </Paged>
          )}
        </section>
      )}
    </>
  );
}

function kindPath(path: string, q: string) {
  return q ? `${path}?q=${encodeURIComponent(q)}` : path;
}

function KindLink({ to, label }: { to: string; label: string }) {
  return (
    <NavLink
      to={to}
      className={({ isActive }) => `rounded-md px-3 py-2 text-sm font-semibold ${isActive ? "bg-sky-50 text-accent" : "text-slate-600 hover:bg-slate-50"}`}
    >
      {label}
    </NavLink>
  );
}
