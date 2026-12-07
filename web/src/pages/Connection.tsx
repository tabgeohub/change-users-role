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
    <div className="connection-layout">
      <div className="connection-intro"><p className="eyebrow">ORGANIZATION WORKSPACE</p><h1>Your organization.<br /> One place to manage it.</h1><p>Connect to your ArcGIS portal to manage member access, explore content, and keep ownership up to date.</p><div className="capability-list"><div><span>01</span><section><h3>People & access</h3><p>Find members and manage their roles and user types.</p></section></div><div><span>02</span><section><h3>Content & ownership</h3><p>Search items and groups, and transfer them between members.</p></section></div><div><span>03</span><section><h3>Licenses & extensions</h3><p>Review availability and assign eligible add-ons.</p></section></div></div></div>
      <div className="connection-forms">
      {session.signed_in && (
        <section className="panel">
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
      <section className="panel connection-card">
        <h2 className="text-xl font-semibold">{session.signed_in ? "Sign in as someone else" : "Sign in"}</h2>
        <p className="mt-2 text-slate-500">
          Choose your portal and enter your ArcGIS credentials. Your user type determines the tools available to you.
        </p>
        <form onSubmit={onSubmit} className="mt-4 grid gap-3">
          <Field label="Portal URL">
            <select required value={portalUrl} onChange={(event) => setPortalUrl(event.target.value)} className={inputClass}>
              {portalUrls.map((url) => (
                <option key={url} value={url}>{["Development", "Test", "Acceptance", "Production"][portalUrls.indexOf(url)]}</option>
              ))}
            </select>
          </Field>
          <p className="portal-address">{portalUrl}</p>
          <Field label="Username">
            <input required value={username} autoComplete="username" onChange={(event) => setUsername(event.target.value)} className={inputClass} />
          </Field>
          <Field label="Password">
            <input required type="password" value={password} autoComplete="current-password" onChange={(event) => setPassword(event.target.value)} className={inputClass} />
          </Field>
          {error && <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
          <button type="submit" disabled={pending} className={buttonClass}>
            {pending ? "Connecting…" : "Connect to portal"}
          </button>
        </form>
        <p className="connection-note">Viewers can search members, items, and groups. Management tools are available to other user types. Portal actions use the configured background account.</p>
      </section>
      </div>
    </div>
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

export const inputClass = "input";
export const buttonClass = "button-primary";
