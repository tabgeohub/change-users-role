import { useEffect, useRef, useState, type ReactNode } from "react";
import { buttonClass, inputClass } from "./Connection";

export function ConfirmDialog({
  title,
  children,
  confirmLabel,
  pending,
  disabled,
  wide,
  onConfirm,
  onCancel,
}: {
  title: string;
  children: ReactNode;
  confirmLabel: string;
  pending?: boolean;
  disabled?: boolean;
  wide?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const dialog = useRef<HTMLDivElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    cancel.current?.focus();
    return () => { document.body.style.overflow = overflow; previous?.focus(); };
  }, []);
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Tab") {
        const buttons = Array.from(dialog.current?.querySelectorAll<HTMLButtonElement>("button:not(:disabled)") || []);
        if (!buttons.length) { event.preventDefault(); dialog.current?.focus(); return; }
        const first = buttons[0];
        const last = buttons[buttons.length - 1];
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
      }
      if (event.key === "Escape" && !pending) onCancel();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onCancel, pending]);

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-900/40 p-4" role="presentation" onClick={() => { if (!pending) onCancel(); }}>
      <div
        ref={dialog}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        aria-describedby="confirm-description"
        className={`w-full rounded-xl bg-white p-5 shadow-lg ${wide ? "max-w-xl" : "max-w-md"}`}
        onClick={(event) => event.stopPropagation()}
      >
        <h2 id="confirm-title" className="text-lg font-semibold">{title}</h2>
        <div id="confirm-description" className="mt-2 text-slate-600">{children}</div>
        <div className="mt-4 flex justify-end gap-2">
          <button ref={cancel} type="button" disabled={pending} onClick={onCancel} className="rounded-md border border-slate-300 px-4 py-2 font-semibold text-slate-700 disabled:opacity-60">
            Cancel
          </button>
          <button type="button" disabled={pending || disabled} onClick={onConfirm} className={buttonClass}>
            {pending ? "Working…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

export function DestinationDialog({
  title,
  description,
  dummyUsername,
  pending,
  confirmLabel,
  onConfirm,
  onCancel,
}: {
  title: string;
  description: ReactNode;
  dummyUsername: string;
  pending?: boolean;
  confirmLabel: string;
  onConfirm: (username: string) => void;
  onCancel: () => void;
}) {
  const dummy = dummyUsername.trim();
  const [kind, setKind] = useState<"dummy" | "new">(dummy ? "dummy" : "new");
  const [newUser, setNewUser] = useState("");
  const target = kind === "dummy" ? dummy : newUser.trim();

  return (
    <ConfirmDialog
      title={title}
      confirmLabel={confirmLabel}
      pending={pending}
      disabled={!target}
      onConfirm={() => { if (target) onConfirm(target); }}
      onCancel={onCancel}
    >
      {description}
      <fieldset className="mt-3 grid gap-3">
        <legend className="text-sm font-semibold text-slate-800">Destination</legend>
        <label className={`flex cursor-pointer items-start gap-2 rounded-lg border p-3 ${kind === "dummy" ? "border-accent bg-sky-50" : "border-slate-200"} ${dummy ? "" : "opacity-50"}`}>
          <input type="radio" name="item-destination" checked={kind === "dummy"} disabled={!dummy} onChange={() => setKind("dummy")} className="mt-1" />
          <span>
            <span className="block font-semibold text-slate-800">Dummy user</span>
            <span className="block text-sm text-slate-500">{dummy ? dummy : "Set ARCGIS_DUMMY_USERNAME to enable this option."}</span>
          </span>
        </label>
        <label className={`grid cursor-pointer gap-2 rounded-lg border p-3 ${kind === "new" ? "border-accent bg-sky-50" : "border-slate-200"}`}>
          <span className="flex items-start gap-2">
            <input type="radio" name="item-destination" checked={kind === "new"} onChange={() => setKind("new")} className="mt-1" />
            <span className="font-semibold text-slate-800">New user</span>
          </span>
          <input
            value={newUser}
            placeholder="username"
            disabled={kind !== "new" || pending}
            onChange={(event) => setNewUser(event.target.value)}
            className={inputClass}
          />
        </label>
      </fieldset>
    </ConfirmDialog>
  );
}

export function RecipientPickerDialog({
  title,
  description,
  people,
  pending,
  confirmLabel,
  onConfirm,
  onCancel,
}: {
  title: string;
  description: ReactNode;
  people: { username: string; full_name: string; user_type?: string; role?: string; group_role?: string }[];
  pending?: boolean;
  confirmLabel: string;
  onConfirm: (username: string) => void;
  onCancel: () => void;
}) {
  const [search, setSearch] = useState("");
  const [chosen, setChosen] = useState(people.length === 1 ? people[0].username : "");
  const needle = search.trim().toLowerCase();
  const filtered = people.filter((person) => {
    if (!needle) return true;
    return [person.full_name, person.username, person.user_type, person.role, person.group_role]
      .some((value) => String(value || "").toLowerCase().includes(needle));
  });

  return (
    <ConfirmDialog
      title={title}
      confirmLabel={confirmLabel}
      pending={pending}
      disabled={!chosen}
      wide
      onConfirm={() => { if (chosen) onConfirm(chosen); }}
      onCancel={onCancel}
    >
      {description}
      {people.length > 5 && (
        <input
          value={search}
          placeholder="Search members"
          onChange={(event) => setSearch(event.target.value)}
          className={`${inputClass} mt-3`}
        />
      )}
      <div className="mt-3 max-h-72 overflow-auto rounded-lg border border-slate-200">
        {filtered.length === 0 ? (
          <p className="px-3 py-2 text-sm text-slate-500">No members match this search.</p>
        ) : (
          <ul>
            {filtered.map((person) => (
              <li key={person.username} className={`border-t border-slate-100 first:border-t-0 ${chosen === person.username ? "bg-sky-50" : ""}`}>
                <label className="flex cursor-pointer items-start gap-2 px-3 py-2">
                  <input type="radio" name="group-recipient" checked={chosen === person.username} onChange={() => setChosen(person.username)} className="mt-1" />
                  <span>
                    <span className="block font-semibold text-slate-800">{person.full_name || person.username}</span>
                    <span className="block font-mono text-sm text-slate-500">{person.username}</span>
                    {(person.group_role || person.role) && (
                      <span className="block text-sm text-slate-500">{person.group_role === "owner" ? "Group owner" : person.group_role === "manager" ? "Group manager" : person.role}</span>
                    )}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        )}
      </div>
    </ConfirmDialog>
  );
}
