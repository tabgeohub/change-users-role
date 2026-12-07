import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { BrowserRouter, Navigate, NavLink, Outlet, Route, Routes, useNavigate } from "react-router-dom";
import { emptySession, getSession, signIn, signOut } from "./api";
import type { Session } from "./types";
import { CatalogPage } from "./pages/Catalog";
import { ExtensionsPage } from "./pages/Extensions";
import { ConnectionPage } from "./pages/Connection";
import { MemberPage } from "./pages/Member";
import { OwnershipPage } from "./pages/Ownership";
import { SearchPage } from "./pages/Search";
import { ManyUsersPage, UsersPage } from "./pages/Users";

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
    `block rounded-md px-3 py-2 text-sm font-semibold whitespace-nowrap ${isActive ? "bg-sky-50 text-[#0079c1]" : "text-slate-600 hover:bg-slate-50"}`;

  async function onSignOut() {
    setSession(await signOut().catch(() => emptySession));
    navigate("/");
  }

  return (
    <div className="min-h-screen bg-slate-100 text-slate-900">
      <header className="bg-[#0079c1] text-white">
        <div className="flex items-center justify-between gap-4 px-5 py-5">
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
      <div className="flex min-h-[calc(100vh-5.5rem)] flex-col md:flex-row">
        <aside className="w-full shrink-0 border-b border-slate-200 bg-white md:w-64 md:border-r md:border-b-0">
          <nav className="flex gap-1 overflow-x-auto p-3 md:flex-col">
            {(!session.signed_in || session.can_manage) && (
              <NavLink to="/" end className={link}>
                Connection
              </NavLink>
            )}
            {session.signed_in && (
              <>
                <NavLink to="/users" end className={link}>
                  Find a user
                </NavLink>
                <NavLink to="/users/many" className={link}>
                  Find users
                </NavLink>
                <NavLink to="/search/users" className={link}>
                  Search users
                </NavLink>
                <NavLink to="/search/items" className={link}>
                  Search items
                </NavLink>
                <NavLink to="/search/groups" className={link}>
                  Search groups
                </NavLink>
              </>
            )}
            {session.can_manage && (
              <>
                <NavLink to="/types" className={link}>
                  Roles and types description
                </NavLink>
                <NavLink to="/extensions" className={link}>
                  Extensions (add-ons)
                </NavLink>
                <NavLink to="/items" className={link}>
                  Change items ownership
                </NavLink>
                <NavLink to="/groups" className={link}>
                  Change groups ownership
                </NavLink>
              </>
            )}
          </nav>
        </aside>
        <main className="grid min-w-0 flex-1 content-start gap-5 px-5 py-6">
          <Outlet />
        </main>
      </div>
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
            <Route path="/users/many" element={<RequireAuth><ManyUsersPage /></RequireAuth>} />
            <Route path="/search" element={<Navigate to="/search/users" replace />} />
            <Route path="/search/users" element={<RequireAuth><SearchPage key="users" kind="users" /></RequireAuth>} />
            <Route path="/search/items" element={<RequireAuth><SearchPage key="items" kind="items" /></RequireAuth>} />
            <Route path="/search/groups" element={<RequireAuth><SearchPage key="groups" kind="groups" /></RequireAuth>} />
            <Route path="/users/:username" element={<RequireAuth manager><MemberPage /></RequireAuth>} />
            <Route path="/types" element={<RequireAuth manager><CatalogPage /></RequireAuth>} />
            <Route path="/extensions" element={<RequireAuth manager><ExtensionsPage /></RequireAuth>} />
            <Route path="/items" element={<RequireAuth manager><OwnershipPage key="items" kind="items" /></RequireAuth>} />
            <Route path="/groups" element={<RequireAuth manager><OwnershipPage key="groups" kind="groups" /></RequireAuth>} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </SessionContext.Provider>
  );
}
