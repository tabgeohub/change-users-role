import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { BrowserRouter, Navigate, NavLink, Outlet, Route, Routes, useNavigate } from "react-router-dom";
import { emptySession, getSession, signIn, signOut } from "./api";
import type { Session } from "./types";
import { CatalogPage } from "./pages/Catalog";
import { ConnectionPage } from "./pages/Connection";
import { MemberPage } from "./pages/Member";
import { OwnershipPage } from "./pages/Ownership";
import { UsersPage } from "./pages/Users";

type SessionApi = {
  session: Session;
  setSession: (session: Session) => void;
};

const SessionContext = createContext<SessionApi | null>(null);

export function useSession() {
  const value = useContext(SessionContext);
  if (!value) throw new Error("Session is unavailable.");
  return value;
}

function RequireAuth({ manager, children }: { manager?: boolean; children: ReactNode }) {
  const { session } = useSession();
  if (!session.signed_in) return <Navigate to="/" replace />;
  if (manager && !session.can_manage) return <Navigate to="/users" replace />;
  return children;
}

function Shell() {
  const { session, setSession } = useSession();
  const navigate = useNavigate();
  const link = ({ isActive }: { isActive: boolean }) =>
    `px-3 py-3 text-sm font-semibold ${isActive ? "border-b-2 border-[#0079c1] text-[#0079c1]" : "text-slate-500"}`;

  async function onSignOut() {
    setSession(await signOut().catch(() => emptySession));
    navigate("/");
  }

  return (
    <div className="min-h-screen bg-slate-100 text-slate-900">
      <header className="bg-[#0079c1] text-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-5 py-5">
          <div>
            <p className="text-xs font-semibold tracking-[0.14em] text-white/80">ARCGIS</p>
            <h1 className="text-2xl font-semibold">{session.organization || "Dashboard"}</h1>
          </div>
          {session.signed_in && (
            <button
              type="button"
              onClick={onSignOut}
              className="rounded border border-white/75 px-3 py-1.5 text-sm font-semibold hover:bg-white/10"
            >
              Sign out
            </button>
          )}
        </div>
      </header>
      <nav className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap px-2">
          {(!session.signed_in || session.can_manage) && (
            <NavLink to="/" end className={link}>
              Connection
            </NavLink>
          )}
          {session.signed_in && (
            <NavLink to="/users" className={link}>
              Users
            </NavLink>
          )}
          {session.can_manage && (
            <>
              <NavLink to="/types" className={link}>
                Roles and types description
              </NavLink>
              <NavLink to="/items" className={link}>
                Change items ownership
              </NavLink>
              <NavLink to="/groups" className={link}>
                Change groups ownership
              </NavLink>
            </>
          )}
        </div>
      </nav>
      <main className="mx-auto grid max-w-5xl gap-5 px-5 py-6">
        <Outlet />
      </main>
    </div>
  );
}

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const value = useMemo(() => (session ? { session, setSession } : null), [session]);

  useEffect(() => {
    const controller = new AbortController();
    getSession(controller.signal)
      .then(setSession)
      .catch(() => setSession(emptySession));
    return () => controller.abort();
  }, []);

  if (!value) {
    return <p className="p-8 text-slate-500">Loading…</p>;
  }

  return (
    <SessionContext.Provider value={value}>
      <BrowserRouter>
        <Routes>
          <Route element={<Shell />}>
            <Route path="/" element={<ConnectionPage signIn={signIn} />} />
            <Route path="/users" element={<RequireAuth><UsersPage /></RequireAuth>} />
            <Route path="/users/:username" element={<RequireAuth manager><MemberPage /></RequireAuth>} />
            <Route path="/types" element={<RequireAuth manager><CatalogPage /></RequireAuth>} />
            <Route path="/items" element={<RequireAuth manager><OwnershipPage key="items" kind="items" /></RequireAuth>} />
            <Route path="/groups" element={<RequireAuth manager><OwnershipPage key="groups" kind="groups" /></RequireAuth>} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </SessionContext.Provider>
  );
}
