import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { ApiError } from "../api";
import { useSession } from "../App";
import type { Session } from "../types";

const portalOptions = [
  { label: "Development", url: "https://ont-age.intranet.rijkswaterstaat.nl/portal" },
  { label: "Test", url: "https://tst-age.intranet.rijkswaterstaat.nl/portal" },
  { label: "Acceptance", url: "https://acc-age.intranet.rijkswaterstaat.nl/portal" },
];

export function ConnectionPage({ signIn }: { signIn: (portal: string, username: string, password: string) => Promise<Session> }) {
  const { session, setSession } = useSession();
  const [params, setParams] = useSearchParams();
  const [portalUrl, setPortalUrl] = useState(portalOptions[0].url);
  const [username, setUsername] = useState(session.account);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  useEffect(() => {
    const authError = params.get("auth_error");
    if (!authError) return;
    setError(authError);
    const next = new URLSearchParams(params);
    next.delete("auth_error");
    setParams(next, { replace: true });
  }, [params, setParams]);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError("");
    try {
      const next = await signIn(portalUrl, username, password);
      setPassword("");
      setSession(next);
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : "Could not sign in.");
    } finally {
      setPending(false);
    }
  }

  function onKeycloak() {
    setError("");
    const query = new URLSearchParams({ portal_url: portalUrl });
    window.location.href = `/api/auth/keycloak/login?${query}`;
  }

  return (
    <div className="connection-layout">
      <div className="connection-intro"><p className="eyebrow">ORGANIZATION WORKSPACE</p><h1>Your organization.<br /> One place to manage it.</h1><p>Connect to your ArcGIS portal to manage member access, explore content, and keep ownership up to date.</p><div className="capability-list"><div><span>01</span><section><h3>People & access</h3><p>Find members and manage their roles and user types.</p></section></div><div><span>02</span><section><h3>Content & ownership</h3><p>Search items and groups, and transfer them between members.</p></section></div><div><span>03</span><section><h3>Licenses & extensions</h3><p>Review availability and assign eligible add-ons.</p></section></div></div></div>
      <div className="connection-forms">
      <section className="panel connection-card">
        <h2 className="text-xl font-semibold">Sign in</h2>
        <p className="mt-2 text-slate-500">
          Choose your portal, then sign in with your Windows / Keycloak account or with ArcGIS credentials.
        </p>
        <div className="mt-4 grid gap-3">
          <Field label="Portal URL">
            <select required value={portalUrl} onChange={(event) => setPortalUrl(event.target.value)} className={inputClass}>
              {portalOptions.map((option) => (
                <option key={option.url} value={option.url}>{option.label}</option>
              ))}
            </select>
          </Field>
          <p className="portal-address">{portalUrl}</p>
          {session.keycloak_enabled && (
            <>
              <button type="button" disabled={pending} onClick={onKeycloak} className={buttonClass}>
                Sign in with current Windows user
              </button>
              <p className="text-sm text-slate-500">Uses Keycloak. If your browser can pass the Windows session, you will not enter another password. Access still requires the configured Keycloak role.</p>
              <div className="flex items-center gap-3 text-sm text-slate-400"><span className="h-px flex-1 bg-slate-200" /><span>or</span><span className="h-px flex-1 bg-slate-200" /></div>
            </>
          )}
        </div>
        <form onSubmit={onSubmit} className="mt-3 grid gap-3">
          <Field label="Username">
            <input required value={username} autoComplete="username" onChange={(event) => setUsername(event.target.value)} className={inputClass} />
          </Field>
          <Field label="Password">
            <input required type="password" value={password} autoComplete="current-password" onChange={(event) => setPassword(event.target.value)} className={inputClass} />
          </Field>
          {error && <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
          <button type="submit" disabled={pending} className={buttonClass}>
            {pending ? "Connecting and loading members…" : "Connect with ArcGIS password"}
          </button>
          {pending && <p className="text-sm text-slate-500">The workspace opens after every member, user type, and role is loaded.</p>}
        </form>
        <p className="connection-note">Viewers can search members, items, and groups. Management tools are available to other user types. Portal actions use the configured background account.</p>
      </section>
      </div>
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
