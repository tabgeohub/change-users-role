import { useEffect, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { useSession } from "../App";

const portalOptions = [
  { label: "Development", url: "https://ont-age.intranet.rijkswaterstaat.nl/portal" },
  { label: "Test", url: "https://tst-age.intranet.rijkswaterstaat.nl/portal" },
  { label: "Acceptance", url: "https://acc-age.intranet.rijkswaterstaat.nl/portal" },
];

export function ConnectionPage() {
  const { session } = useSession();
  const [params, setParams] = useSearchParams();
  const [portalUrl, setPortalUrl] = useState(portalOptions[0].url);
  const [error, setError] = useState("");

  useEffect(() => {
    const authError = params.get("auth_error");
    if (!authError) return;
    setError(authError);
    const next = new URLSearchParams(params);
    next.delete("auth_error");
    setParams(next, { replace: true });
  }, [params, setParams]);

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
          Choose your portal, then continue with Rijkswaterstaat Single Sign-On.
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
          {error && <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
          <button type="button" disabled={!session.keycloak_enabled} onClick={onKeycloak} className={buttonClass}>
            Rijkswaterstaat Single Sign-On
          </button>
          {!session.keycloak_enabled && (
            <p className="text-sm text-slate-500">Keycloak is not configured. Set KEYCLOAK_* values in .env.</p>
          )}
        </div>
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
