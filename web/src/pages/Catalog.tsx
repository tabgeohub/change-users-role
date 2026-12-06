import { useEffect, useState } from "react";
import { ApiError, getCatalog } from "../api";
import type { LicenseOption } from "../types";

export function CatalogPage() {
  const [userTypes, setUserTypes] = useState<LicenseOption[]>([]);
  const [roles, setRoles] = useState<LicenseOption[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    getCatalog(controller.signal)
      .then((result) => {
        setUserTypes(result.user_types);
        setRoles(result.roles);
      })
      .catch((exc) => {
        if (!controller.signal.aborted) setError(exc instanceof ApiError ? exc.message : "Could not load the catalog.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, []);

  if (loading) return <p className="text-slate-500">Loading user types and roles…</p>;
  if (error) return <p className="rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>;

  return (
    <>
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="text-xl font-semibold">User types</h2>
        <p className="mt-2 text-slate-500">Every user type in the organization. Privileges are what the type allows. Restrictions are what it cannot do, including apps and extensions other types include. A member can use a privilege only when both the user type and the role allow it.</p>
        <div className="mt-4 grid gap-4">
          {userTypes.map((item) => (
            <details key={item.id} className="group rounded-lg border border-slate-200">
              <summary className="flex cursor-pointer items-center justify-between gap-3 p-4 [&::-webkit-details-marker]:hidden">
                <span>
                  <span className="block text-lg font-semibold">{item.name}</span>
                  <span className="mt-1 block text-sm font-normal text-slate-500">{item.assigned || 0} assigned · {item.remaining == null ? "licenses available" : `${item.remaining} remaining`}</span>
                </span>
                <svg className="h-5 w-5 shrink-0 text-slate-400 transition-transform group-open:rotate-180" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
                  <path fillRule="evenodd" d="M5.23 7.21a.75.75 0 0 1 1.06.02L10 11.17l3.71-3.94a.75.75 0 1 1 1.08 1.04l-4.25 4.5a.75.75 0 0 1-1.08 0l-4.25-4.5a.75.75 0 0 1 .02-1.06z" clipRule="evenodd" />
                </svg>
              </summary>
              <div className="px-4 pb-4">
                {item.description && <p>{item.description}</p>}
                <div className="mt-3 grid gap-4 md:grid-cols-2">
                  <div>
                    <h4 className="font-semibold">Privileges</h4>
                    <List items={item.privileges} empty="No privileges are recorded for this user type." />
                    {!!item.included_apps?.length && <><h4 className="mt-3 font-semibold">Included apps</h4><List items={item.included_apps} /></>}
                    {!!item.extensions?.length && <><h4 className="mt-3 font-semibold">Included extensions</h4><List items={item.extensions} /></>}
                  </div>
                  <div>
                    <h4 className="font-semibold">Restrictions</h4>
                    <List items={item.restrictions} empty="No restrictions are recorded for this user type." muted />
                  </div>
                </div>
              </div>
            </details>
          ))}
        </div>
      </section>
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="text-xl font-semibold">Roles</h2>
        <p className="mt-2 text-slate-500">Every role in the organization. Privileges are granted by the role. Restrictions are privileges the Administrator role has that this role does not.</p>
        <div className="mt-4 grid gap-4">
          {roles.map((item) => (
            <details key={item.id} className="group rounded-lg border border-slate-200">
              <summary className="flex cursor-pointer items-center justify-between gap-3 p-4 [&::-webkit-details-marker]:hidden">
                <span>
                  <span className="block text-lg font-semibold">{item.name}</span>
                  <span className="mt-1 block text-sm font-normal text-slate-500">{item.assigned || 0} member{item.assigned === 1 ? "" : "s"}</span>
                </span>
                <svg className="h-5 w-5 shrink-0 text-slate-400 transition-transform group-open:rotate-180" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
                  <path fillRule="evenodd" d="M5.23 7.21a.75.75 0 0 1 1.06.02L10 11.17l3.71-3.94a.75.75 0 1 1 1.08 1.04l-4.25 4.5a.75.75 0 0 1-1.08 0l-4.25-4.5a.75.75 0 0 1 .02-1.06z" clipRule="evenodd" />
                </svg>
              </summary>
              <div className="px-4 pb-4">
                {item.description && <p>{item.description}</p>}
                <div className="mt-3 grid gap-4 md:grid-cols-2">
                  <div>
                    <h4 className="font-semibold">Privileges</h4>
                    <List items={item.privileges} empty="No privileges are granted by this role." />
                  </div>
                  <div>
                    <h4 className="font-semibold">Restrictions</h4>
                    <List items={item.restrictions} muted />
                  </div>
                </div>
              </div>
            </details>
          ))}
        </div>
      </section>
    </>
  );
}

function List({ items, empty, muted }: { items: string[]; empty?: string; muted?: boolean }) {
  if (!items.length) return empty ? <p className="mt-1 text-sm text-slate-500">{empty}</p> : null;
  return (
    <ul className={`mt-1 list-disc pl-5 text-sm ${muted ? "text-red-900" : ""}`}>
      {items.map((item) => <li key={item}>{item}</li>)}
    </ul>
  );
}
