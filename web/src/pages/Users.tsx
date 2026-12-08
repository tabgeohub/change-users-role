import { Table } from "../Table";
import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError, getPeople, searchUser } from "../api";
import { useSession } from "../App";
import { ExportButtons } from "../ExportButtons";
import type { ExportColumn } from "../export";
import { groupColumns, itemColumns, personColumns } from "../exportColumns";
import { buttonClass, inputClass } from "./Connection";
import { formatDate } from "../dates";
import { GroupTitles, sharingLabel } from "../GroupTitles";
import { Paged } from "./paging";
import type { ContentGroup, ContentItem, Person } from "../types";

const searchHint = "Username, name, id, user type, or role";

function personMatches(person: Person, text: string) {
  const needle = text.trim().toLowerCase();
  if (!needle) return true;
  return [person.full_name, person.username, person.id, person.user_type, person.user_type_id, person.role, person.role_id]
    .some((value) => String(value || "").toLowerCase().includes(needle));
}

export function UsersPage() {
  const { session } = useSession();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const username = params.get("username") ?? "";
  const [draft, setDraft] = useState(q);
  const [people, setPeople] = useState<Person[]>([]);
  const [person, setPerson] = useState<Person | null>(null);
  const [items, setItems] = useState<ContentItem[]>([]);
  const [groups, setGroups] = useState<ContentGroup[]>([]);
  const [truncated, setTruncated] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [searched, setSearched] = useState(false);

  useEffect(() => {
    setDraft(q);
  }, [q]);

  useEffect(() => {
    if (!q && !username) {
      setPeople([]);
      setPerson(null);
      setItems([]);
      setGroups([]);
      setTruncated(false);
      setSearched(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError("");
    searchUser(q || username, controller.signal, { username: username || undefined, details: true })
      .then((result) => {
        setPeople(result.people || []);
        setPerson(result.person);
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
  }, [q, username]);

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    setParams(text ? { q: text } : {});
  }

  const showChoices = searched && !username && people.length > 1;

  return (
    <>
      <SearchPanel title="Find a user" text="Search one member, then open the items and groups they own." draft={draft} onDraft={setDraft} onSubmit={onSubmit} />
      {!q && <div className="empty-state"><h3>Start with a member</h3><p>Search by name, username, ID, user type, or role to find members in your organization.</p></div>}
      {error && <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      {loading && <p className="text-slate-500">Searching…</p>}
      {!loading && searched && people.length === 0 && <p className="panel text-slate-500">No members match {q || username}.</p>}
      {truncated && <p className="text-sm text-slate-500">Showing the first {people.length} matches. Refine the search to narrow the list.</p>}
      {!loading && showChoices && (
        <PeopleTable
          people={people}
          resetKey={q || username}
          canManage={session.can_manage}
          onChoose={(choice) => setParams({ q, username: choice.username })}
        />
      )}
      {!loading && person && !showChoices && (
        <>
          {people.length > 1 && (
            <p>
              <button type="button" className="text-accent" onClick={() => setParams({ q })}>Back to {people.length} matches</button>
            </p>
          )}
          <section className="panel">
            <h2 className="text-xl font-semibold">{person.full_name || person.username}</h2>
            <p className="mt-1 font-mono text-sm text-slate-500">{person.username}{person.id && person.id !== person.username ? ` · ${person.id}` : ""}</p>
            <p className="mt-3 flex flex-wrap gap-2">
              <span className="rounded-full bg-sky-100 px-2 py-1 text-sm text-sky-900">{person.user_type}</span>
              <span className="rounded-full bg-slate-100 px-2 py-1 text-sm">{person.role}</span>
            </p>
            {session.can_manage && (
              <p className="mt-3">
                <Link className="text-accent" to={`/users/${encodeURIComponent(person.username)}`}>Change type or role</Link>
              </p>
            )}
          </section>
          <div className="grid gap-5 lg:grid-cols-[1.4fr_0.8fr]">
            <RecordCard title="Items" count={items.length} noun="item" empty="This member owns no items." exportFilename={`${person.username}-items`} exportColumns={itemColumns} exportRows={items}>
              <Paged items={items} resetKey={person.username}>
                {(rows) => (
                  <Table className="mt-3 w-full text-left text-sm">
                    <thead className="text-slate-500">
                      <tr><th className="py-2">Title</th><th>Type</th><th>Folder</th><th>Created</th><th>Last modified</th><th>Sharing</th><th>Groups</th></tr>
                    </thead>
                    <tbody>
                      {rows.map((item) => (
                        <tr key={item.id} className="border-t border-slate-100">
                          <td className="py-2 pr-3">{item.title}</td>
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
                )}
              </Paged>
            </RecordCard>
            <RecordCard title="Groups" count={groups.length} noun="group" empty="This member owns no groups." exportFilename={`${person.username}-groups`} exportColumns={groupColumns} exportRows={groups}>
              <Paged items={groups} resetKey={person.username}>
                {(rows) => (
                  <Table className="mt-3 w-full text-left text-sm">
                    <thead className="text-slate-500"><tr><th className="py-2">Title</th></tr></thead>
                    <tbody>
                      {rows.map((group) => (
                        <tr key={group.id} className="border-t border-slate-100"><td className="py-2">{group.title}</td></tr>
                      ))}
                    </tbody>
                  </Table>
                )}
              </Paged>
            </RecordCard>
          </div>
        </>
      )}
    </>
  );
}

export function ManyUsersPage() {
  const { session } = useSession();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const [draft, setDraft] = useState(q);
  const [people, setPeople] = useState<Person[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const filtered = useMemo(() => people.filter((person) => personMatches(person, q)), [people, q]);

  useEffect(() => {
    setDraft(q);
  }, [q]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    getPeople(controller.signal)
      .then((result) => setPeople(result.people || []))
      .catch((exc) => {
        if (controller.signal.aborted) return;
        setError(exc instanceof ApiError ? exc.message : "Could not load members.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, []);

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    setParams(text ? { q: text } : {});
  }

  return (
    <>
      <SearchPanel
        title="Find users"
        text="All organization members are listed below, 20 per page. Search filters this list by name, username, id, user type, or role."
        draft={draft}
        onDraft={setDraft}
        onSubmit={onSubmit}
        required={false}
      />
      {error && <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      {loading && <p className="text-slate-500">Loading members…</p>}
      {!loading && !error && people.length === 0 && <p className="panel text-slate-500">No members were loaded for this organization.</p>}
      {!loading && !error && people.length > 0 && filtered.length === 0 && <p className="panel text-slate-500">No members match {q}.</p>}
      {!loading && people.length > 0 && filtered.length > 0 && (
        <PeopleTable
          people={filtered}
          resetKey={q || "all"}
          canManage={session.can_manage}
          subtitle={q.trim() ? `${filtered.length} of ${people.length} members · 20 per page` : `${people.length} members · 20 per page`}
        />
      )}
    </>
  );
}

function SearchPanel({ title, text, draft, onDraft, onSubmit, required = true }: {
  title: string;
  text: string;
  draft: string;
  onDraft: (value: string) => void;
  onSubmit: (event: FormEvent) => void;
  required?: boolean;
}) {
  return (
    <section className="panel">
      <h2 className="text-xl font-semibold">{title}</h2>
      <p className="mt-2 text-slate-500">{text}</p>
      <form onSubmit={onSubmit} className="mt-4 flex flex-wrap items-end gap-3">
        <label className="grid min-w-0 basis-64 flex-1 gap-1 text-sm font-semibold">
          Search
          <input required={required} value={draft} placeholder={searchHint} onChange={(event) => onDraft(event.target.value)} className={inputClass} />
        </label>
        <button type="submit" className={buttonClass}>Search</button>
      </form>
    </section>
  );
}

function PeopleTable({ people, resetKey, canManage, onChoose, subtitle }: { people: Person[]; resetKey: string; canManage: boolean; onChoose?: (person: Person) => void; subtitle?: string }) {
  return (
    <section className="overflow-x-auto panel">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold">{people.length} member{people.length === 1 ? "" : "s"}</h2>
          {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
        </div>
        <ExportButtons filename="members" columns={personColumns} rows={people} />
      </div>
      <Paged items={people} resetKey={resetKey} pageSize={20}>
        {(rows) => (
          <Table className="mt-3 w-full text-left text-sm">
            <thead className="text-slate-500">
              <tr>
                <th className="py-2 pr-3">Name</th>
                <th className="pr-3">Username</th>
                <th className="pr-3">Id</th>
                <th className="pr-3">Type</th>
                <th className="pr-3">Role</th>
                {canManage && <th />}
              </tr>
            </thead>
            <tbody>
              {rows.map((person) => (
                <tr key={person.username} className="border-t border-slate-100">
                  <td className="py-2 pr-3">
                    {onChoose ? (
                      <button type="button" className="text-left text-accent" onClick={() => onChoose(person)}>{person.full_name || person.username}</button>
                    ) : (
                      person.full_name || person.username
                    )}
                  </td>
                  <td className="pr-3 font-mono">{person.username}</td>
                  <td className="pr-3 font-mono">{person.id || person.username}</td>
                  <td className="pr-3">{person.user_type}</td>
                  <td className="pr-3">{person.role}</td>
                  {canManage && (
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
    </section>
  );
}

function RecordCard<T>({
  title,
  count,
  noun,
  empty,
  children,
  exportFilename,
  exportColumns,
  exportRows,
}: {
  title: string;
  count: number;
  noun: string;
  empty: string;
  children: ReactNode;
  exportFilename?: string;
  exportColumns?: ExportColumn<T>[];
  exportRows?: T[];
}) {
  return (
    <section className="panel">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold">{title}</h2>
          <p className="mt-1 text-slate-500">{count} {noun}{count === 1 ? "" : "s"}</p>
        </div>
        {exportFilename && exportColumns && exportRows ? (
          <ExportButtons filename={exportFilename} columns={exportColumns} rows={exportRows} />
        ) : null}
      </div>
      {count ? children : <p className="mt-3 text-slate-500">{empty}</p>}
    </section>
  );
}
