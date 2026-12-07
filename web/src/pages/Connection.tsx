import { useState, type FormEvent, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError } from "../api";
import { useSession } from "../App";
import type { Session } from "../types";

const portalUrls = [
  "https://ont-age.intranet.rijkswaterstaat.nl/portal",
  "https://tst-age.intranet.rijkswaterstaat.nl/portal",
  "https://acc-age.intranet.rijkswaterstaat.nl/portal",
  "https://age.intranet.rijkswaterstaat.nl/portal",
];

export function ConnectionPage({ signIn }: { signIn: (portal: string, username: string, password: string) => Promise<Session> }) {
  const { session, setSession } = useSession();
  const navigate = useNavigate();
  const [portalUrl, setPortalUrl] = useState(portalUrls[0]);
  const [username, setUsername] = useState(session.account);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError("");
    try {
      const next = await signIn(portalUrl, username, password);
      setSession(next);
      setPassword("");
      navigate(next.can_manage ? "/" : "/users/many");
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : "Could not sign in.");
    } finally {
      setPending(false);
    }
  }

  return (
    <>
      {session.signed_in && (
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="text-xl font-semibold">Connected</h2>
          <p className="mt-2 text-slate-500">Signed in as {session.full_name || session.account}.</p>
          <dl className="mt-4 grid gap-3 sm:grid-cols-2">
            <Fact label="Organization" value={session.organization} />
            <Fact label="Username" value={session.account} mono />
            <Fact label="User type" value={session.user_type} />
            <Fact label="Role" value={session.role} />
          </dl>
        </section>
      )}
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="text-xl font-semibold">{session.signed_in ? "Sign in as someone else" : "Sign in"}</h2>
        <p className="mt-2 text-slate-500">
          Sign in with your ArcGIS account. Portal actions run as the background account. Viewers only see Find users and item and group search. Other user types can open every page.
        </p>
        <form onSubmit={onSubmit} className="mt-4 grid gap-3">
          <Field label="Portal URL">
            <select required value={portalUrl} onChange={(event) => setPortalUrl(event.target.value)} className={inputClass}>
              {portalUrls.map((url) => (
                <option key={url} value={url}>{url}</option>
              ))}
            </select>
          </Field>
          <Field label="Username">
            <input required value={username} autoComplete="username" onChange={(event) => setUsername(event.target.value)} className={inputClass} />
          </Field>
          <Field label="Password">
            <input required type="password" value={password} autoComplete="current-password" onChange={(event) => setPassword(event.target.value)} className={inputClass} />
          </Field>
          {error && <p className="rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
          <button type="submit" disabled={pending} className={buttonClass}>
            {pending ? "Connecting…" : "Connect"}
          </button>
        </form>
      </section>
    </>
  );
}

function Fact({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
      <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className={`mt-1 ${mono ? "font-mono text-sm" : ""}`}>{value || "—"}</dd>
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="grid gap-1 text-sm font-semibold">
      {label}
      {children}
    </label>
  );
}

export const inputClass =
  "rounded-md border border-slate-300 bg-white px-3 py-2 font-normal outline-none focus:border-[#0079c1] focus:ring-2 focus:ring-[#0079c1]";

export const buttonClass =
  "w-fit rounded-md bg-[#0079c1] px-4 py-2 font-semibold text-white hover:bg-[#005e95] disabled:opacity-60";
