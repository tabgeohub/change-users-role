import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useSession } from "../App";
import { ApiError, getLicenseActivity } from "../api";
import { Table } from "../Table";
import type { LicenseActivityTab, LicenseActivityUser } from "../types";
import { buttonClass } from "./Connection";
import { Paged } from "./paging";

function formatWhen(value: string) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function activityLabel(kinds: string[]) {
  if (!kinds.length) return "—";
  return kinds.map((kind) => kind === "add-ons" ? "add-ons" : kind).join(", ");
}

function UserSection({
  title,
  subtitle,
  users,
  showActivity,
  resetKey,
  canOpenMember,
}: {
  title: string;
  subtitle: string;
  users: LicenseActivityUser[];
  showActivity: boolean;
  resetKey: string;
  canOpenMember: boolean;
}) {
  return (
    <div className="mt-6">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h3 className="font-semibold">{title}</h3>
          <p className="mt-1 text-sm text-slate-500">{subtitle}</p>
        </div>
        <p className="text-sm text-slate-500">{users.length} member{users.length === 1 ? "" : "s"}</p>
      </div>
      {users.length === 0 ? (
        <p className="mt-3 text-slate-500">No members in this section.</p>
      ) : (
        <Paged items={users} resetKey={resetKey}>
          {(rows) => (
            <div className="mt-3 overflow-x-auto">
              <Table className="w-full text-left text-sm">
                <thead className="text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Name</th>
                    <th className="pr-3">Username</th>
                    <th className="pr-3">Role</th>
                    {showActivity && <th className="pr-3">Changes</th>}
                    {showActivity && <th className="pr-3">Activity</th>}
                    {showActivity && <th>Last change</th>}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((person) => (
                    <tr key={person.username} className="border-t border-slate-100">
                      <td className="py-2 pr-3">
                        {canOpenMember ? (
                          <Link className="text-accent" to={`/users/${encodeURIComponent(person.username)}`}>
                            {person.full_name || person.username}
                          </Link>
                        ) : (
                          person.full_name || person.username
                        )}
                      </td>
                      <td className="pr-3 font-mono">{person.username}</td>
                      <td className="pr-3">{person.role || "—"}</td>
                      {showActivity && <td className="pr-3 font-semibold">{person.changes}</td>}
                      {showActivity && <td className="pr-3">{activityLabel(person.activity || [])}</td>}
                      {showActivity && <td>{formatWhen(person.last_change_at)}</td>}
                    </tr>
                  ))}
                </tbody>
              </Table>
            </div>
          )}
        </Paged>
      )}
    </div>
  );
}

export function LicenseActivityPage() {
  const { session } = useSession();
  const [tabs, setTabs] = useState<LicenseActivityTab[]>([]);
  const [matchedPortal, setMatchedPortal] = useState(true);
  const [selectedId, setSelectedId] = useState("professional_plus");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    getLicenseActivity(controller.signal)
      .then((result) => {
        setTabs(result.tabs || []);
        setMatchedPortal(result.matched_portal !== false);
        setSelectedId((current) => {
          if (result.tabs?.some((tab) => tab.id === current)) return current;
          return result.tabs?.[0]?.id || "professional_plus";
        });
      })
      .catch((exc) => {
        if (!controller.signal.aborted) {
          setTabs([]);
          setError(exc instanceof ApiError ? exc.message : "Could not load license activity.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, []);

  const selected = tabs.find((tab) => tab.id === selectedId) || null;

  return (
    <section className="panel">
      <h2 className="text-xl font-semibold">License activity</h2>
      <p className="mt-2 text-slate-500">
        Professional Plus, Professional, and Creator members, split by item, group, and add-on changes from the last 7 days.
      </p>
      {!loading && !matchedPortal && (
        <p className="mt-3 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">
          This portal has no collected organization yet, so the lists use changes from every organization in the migration database.
        </p>
      )}
      <div className="mt-4 flex flex-wrap gap-2" role="tablist" aria-label="License types">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={selectedId === tab.id}
            onClick={() => setSelectedId(tab.id)}
            className={`rounded-md px-3 py-1.5 text-sm font-semibold ${selectedId === tab.id ? "bg-accent text-white" : "bg-slate-100 text-slate-700"}`}
          >
            {tab.label} ({tab.total})
          </button>
        ))}
        {!loading && tabs.length === 0 && (
          <>
            <span className="rounded-md bg-slate-100 px-3 py-1.5 text-sm font-semibold text-slate-500">Professional Plus</span>
            <span className="rounded-md bg-slate-100 px-3 py-1.5 text-sm font-semibold text-slate-500">Professional</span>
            <span className="rounded-md bg-slate-100 px-3 py-1.5 text-sm font-semibold text-slate-500">Creator</span>
          </>
        )}
      </div>
      {loading && <p className="mt-4 text-slate-500">Loading members…</p>}
      {error && <p role="alert" className="mt-4 rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      {!loading && !error && selected && (
        <>
          <div className="mt-4 flex flex-wrap items-start justify-between gap-3">
            <p className="text-sm text-slate-500">
              {selected.label}: {selected.active_count} with changes · {selected.inactive_count} other
            </p>
            <DowngradeAction tab={selected} />
          </div>
          <UserSection
            title="Changes in the last 7 days"
            subtitle="Members who changed items, groups, or add-ons in the last 7 days."
            users={selected.active}
            showActivity
            resetKey={`${selected.id}-active`}
            canOpenMember={session.can_manage}
          />
          <UserSection
            title="Other members"
            subtitle="Members with this user type and no item, group, or add-on changes in the last 7 days."
            users={selected.inactive}
            showActivity={false}
            resetKey={`${selected.id}-inactive`}
            canOpenMember={session.can_manage}
          />
        </>
      )}
    </section>
  );
}

function DowngradeAction({ tab }: { tab: LicenseActivityTab }) {
  const inactiveCount = tab.inactive_count;
  if (tab.id === "professional_plus" || tab.id === "professional") {
    return (
      <div className="max-w-md text-right">
        <button type="button" disabled className={`${buttonClass} disabled:cursor-not-allowed disabled:opacity-50`}>
          Downgrade inactive to Creator
        </button>
        <p className="mt-2 text-xs text-slate-500">
          Will change {inactiveCount} {tab.label} member{inactiveCount === 1 ? "" : "s"} with no recent item, group, or add-on changes to Creator. Disabled for now.
        </p>
      </div>
    );
  }
  return (
    <div className="max-w-md text-right">
      <button type="button" disabled className={`${buttonClass} disabled:cursor-not-allowed disabled:opacity-50`}>
        Reassign inactive Creator content
      </button>
      <p className="mt-2 text-xs text-slate-500">
        For inactive Creators with items or groups: reassign ownership (manual pick or predefined settings), then continue the downgrade flow. Disabled for now.
      </p>
    </div>
  );
}
