import { useEffect, type ReactNode } from "react";
import { buttonClass } from "./Connection";

export function ConfirmDialog({
  title,
  children,
  confirmLabel,
  pending,
  onConfirm,
  onCancel,
}: {
  title: string;
  children: ReactNode;
  confirmLabel: string;
  pending?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape" && !pending) onCancel();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onCancel, pending]);

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-900/40 p-4" role="presentation" onClick={() => { if (!pending) onCancel(); }}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        className="w-full max-w-md rounded-xl bg-white p-5 shadow-lg"
        onClick={(event) => event.stopPropagation()}
      >
        <h2 id="confirm-title" className="text-lg font-semibold">{title}</h2>
        <div className="mt-2 text-slate-600">{children}</div>
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" disabled={pending} onClick={onCancel} className="rounded-md border border-slate-300 px-4 py-2 font-semibold text-slate-700 disabled:opacity-60">
            Cancel
          </button>
          <button type="button" disabled={pending} onClick={onConfirm} className={buttonClass}>
            {pending ? "Working…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
