import { useEffect, useState } from "react";
import { ApiError, getHistory } from "../api";
import { useSession } from "../App";
import { Table } from "../Table";
import type { ActivityEvent, LoginWeekSummary } from "../types";
import { inputClass } from "./Connection";

const ACTION_LABELS: Record<string, string> = {
  user_login: "Sign-in",
  user_logout: "Sign-out",
  member_update: "Role or user type",
  item_reassign: "Item reassign",
  group_reassign: "Group reassign",
  item_rollback: "Item rollback",
  extension_assign: "Extension assign",
  extension_transfer: "Extension transfer",
  admin_request: "Admin request",
};

const FILTERS = [
  { value: "", label: "All activity" },
  { value: "user_login", label: "Sign-ins" },
  { value: "user_logout", label: "Sign-outs" },
  { value: "admin_request", label: "Admin requests" },
  { value: "member_update", label: "Roles & user types" },
  { value: "item_reassign", label: "Item reassign" },
  { value: "group_reassign", label: "Group reassign" },
  { value: "item_rollback", label: "Item rollback" },
  { value: "extension_assign", label: "Extension assign" },
  { value: "extension_transfer", label: "Extension transfer" },
];

function formatWhen(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value || "—";
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function textList(value: unknown): string[] {
  if (Array.isArray(value)) return value.flatMap(textList);
  if (value == null || value === "") return [];
  return [String(value)];
}

function personLabel(name: unknown, username: unknown) {
  const names = textList(name);
  const users = textList(username);
  if (names.length && users.length && names.join(", ") !== users.join(", ")) {
    return `${names.join(", ")} (${users.join(", ")})`;
  }
  return names.join(", ") || users.join(", ") || "";
}

function sideLabel(event: ActivityEvent, side: "from" | "to") {
  const details = event.details || {};
  if (event.action === "member_update") {
    const block = details[side === "from" ? "before" : "after"] as { user_type?: string; role?: string } | undefined;
    if (block) return [block.user_type, block.role].filter(Boolean).join(" · ") || "—";
  }
  const named = personLabel(details[`${side}_name`], details[`${side}_username`] || details[side]);
  return named || "—";
}

function whatChanged(event: ActivityEvent) {
  const details = event.details || {};
  const lines: string[] = [];
  const names = [...new Set([...textList(details.items), ...textList(details.groups), ...textList(details.item_ids), ...textList(details.group_ids)])];
  const summary = event.summary || "";
  if (event.action === "user_login") {
    const license = [details.user_type, details.role].filter(Boolean).join(", ");
    if (license) lines.push(license);
  }
  if (names.length && !names.some((name) => summary.includes(name))) lines.push(names.join(", "));
  if (event.action === "admin_request" && details.category_label) lines.push(String(details.category_label));
  if (details.outcome === "partial") lines.push("Part of this action failed.");
  if (details.outcome === "failed") lines.push("The portal rejected this action.");
  const failed = textList(details.failed);
  if (failed.length) lines.push(`Failed: ${failed.join("; ")}`);
  return lines;
}

export function HistoryPage() {
  const { session } = useSession();
  const selfOnly = session.app_role === "requester";
  const [events, setEvents] = useState<ActivityEvent[]>([]);
  const [total, setTotal] = useState(0);
  const [loginsLastWeek, setLoginsLastWeek] = useState<LoginWeekSummary | null>(null);
  const [action, setAction] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const pageSize = 50;
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    getHistory({ action: action || undefined, limit: pageSize, offset }, controller.signal)
      .then((result) => {
        setEvents(result.events || []);
        setTotal(result.total || 0);
        setLoginsLastWeek(result.logins_last_week || null);
      })
      .catch((exc) => {
        if (!controller.signal.aborted) {
          setEvents([]);
          setTotal(0);
          setLoginsLastWeek(null);
          setError(exc instanceof ApiError ? exc.message : "Could not load activity history.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [action, offset]);

  const page = Math.floor(offset / pageSize);
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const weekUsers = loginsLastWeek?.users || [];

  return (
    <section className="panel">
      <h2 className="text-xl font-semibold">{selfOnly ? "My activity" : "History"}</h2>
      <p className="mt-2 text-slate-500">
        {selfOnly
          ? "Your sign-ins, sign-outs, and requests. Each row shows what you did."
          : "Every workspace action: who signed in, who made the change, what changed, and for items, groups, and extensions who it moved from and to."}
      </p>

      <div className="mt-6">
        <h3 className="font-semibold">{selfOnly ? "Your sign-ins in the last 7 days" : "Sign-ins in the last 7 days"}</h3>
        <p className="mt-1 text-sm text-slate-500">
          {loading && !loginsLastWeek
            ? "Loading…"
            : `${loginsLastWeek?.total_logins || 0} sign-in${(loginsLastWeek?.total_logins || 0) === 1 ? "" : "s"} across ${weekUsers.length} user${weekUsers.length === 1 ? "" : "s"}.`}
        </p>
        {!loading && weekUsers.length === 0 && (
          <p className="mt-3 text-slate-500">No sign-ins recorded in the last week.</p>
        )}
        {weekUsers.length > 0 && (
          <div className="mt-3 overflow-x-auto">
            <Table className="w-full text-left text-sm">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-2 pr-3">User</th>
                  <th className="pr-3">Logins</th>
                  <th>Last sign-in</th>
                </tr>
              </thead>
              <tbody>
                {weekUsers.map((user) => (
                  <tr key={user.username} className="border-t border-slate-100">
                    <td className="py-2 pr-3">
                      <div>{user.full_name || user.username}</div>
                      <div className="font-mono text-xs text-slate-500">{user.username}</div>
                    </td>
                    <td className="pr-3 font-semibold">{user.logins}</td>
                    <td>{formatWhen(user.last_login_at)}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        )}
      </div>

      <div className="mt-8 flex flex-wrap items-end gap-3">
        <label className="grid gap-1 text-sm font-semibold">
          Filter
          <select
            value={action}
            onChange={(event) => {
              setOffset(0);
              setAction(event.target.value);
            }}
            className={inputClass}
          >
            {FILTERS.map((item) => (
              <option key={item.value || "all"} value={item.value}>{item.label}</option>
            ))}
          </select>
        </label>
        <p className="pb-2 text-sm text-slate-500">
          {loading ? "Loading…" : `${total} event${total === 1 ? "" : "s"}`}
        </p>
      </div>
      {error && <p role="alert" className="mt-4 rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      {!loading && !error && events.length === 0 && (
        <p className="mt-4 text-slate-500">No activity recorded yet.</p>
      )}
      {events.length > 0 && (
        <div className="mt-4 overflow-x-auto">
          <Table className="w-full text-left text-sm">
            <thead className="text-slate-500">
              <tr>
                <th className="py-2 pr-3">When</th>
                <th className="pr-3">Who</th>
                <th className="pr-3">Action</th>
                <th className="pr-3">What changed</th>
                <th className="pr-3">From</th>
                <th>To</th>
              </tr>
            </thead>
            <tbody>
              {events.map((event) => {
                const lines = whatChanged(event);
                return (
                  <tr key={event.id} className="border-t border-slate-100 align-top">
                    <td className="py-2 pr-3 whitespace-nowrap">{formatWhen(event.created_at)}</td>
                    <td className="pr-3">
                      <div>{event.actor_full_name || event.actor_username || "—"}</div>
                      {event.actor_username && event.actor_full_name && (
                        <div className="font-mono text-xs text-slate-500">{event.actor_username}</div>
                      )}
                    </td>
                    <td className="pr-3 whitespace-nowrap">{ACTION_LABELS[event.action] || event.action}</td>
                    <td className="pr-3">
                      <div>{event.summary}</div>
                      {lines.length > 0 && (
                        <ul className="mt-1 list-disc pl-4 text-slate-500">
                          {lines.map((line) => <li key={line}>{line}</li>)}
                        </ul>
                      )}
                    </td>
                    <td className="pr-3">{sideLabel(event, "from")}</td>
                    <td>{sideLabel(event, "to")}</td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
        </div>
      )}
      {pages > 1 && (
        <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
          <button
            type="button"
            disabled={page <= 0 || loading}
            onClick={() => setOffset(Math.max(0, offset - pageSize))}
            className="rounded-md border border-slate-300 px-3 py-1.5 font-semibold text-slate-700 disabled:opacity-40"
          >
            Previous
          </button>
          <span className="text-slate-500">Page {page + 1} of {pages}</span>
          <button
            type="button"
            disabled={page >= pages - 1 || loading}
            onClick={() => setOffset(offset + pageSize)}
            className="rounded-md border border-slate-300 px-3 py-1.5 font-semibold text-slate-700 disabled:opacity-40"
          >
            Next
          </button>
        </div>
      )}
    </section>
  );
}
