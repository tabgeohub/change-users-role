import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { BrowserRouter, Navigate, NavLink, Outlet, Route, Routes, useNavigate, useLocation } from "react-router-dom";
import { ApiError, emptySession, getPeople, getSession, signOut } from "./api";
import type { Person, Session } from "./types";
import { CatalogPage } from "./pages/Catalog";
import { ExtensionsPage } from "./pages/Extensions";
import { ConnectionPage } from "./pages/Connection";
import { HistoryPage } from "./pages/History";
import { LicenseActivityPage } from "./pages/LicenseActivity";
import { MemberPage } from "./pages/Member";
import { OwnershipPage } from "./pages/Ownership";
import { RequestPage } from "./pages/Request";
import { SearchPage } from "./pages/Search";
import { ManyUsersPage } from "./pages/Users";

type SessionApi = {
  session: Session;
  setSession: (session: Session) => void;
  people: Person[];
  peopleLoading: boolean;
  peopleError: string;
  refreshPeople: () => Promise<void>;
};

const SessionContext = createContext<SessionApi | null>(null);

export function useSession() {
  const value = useContext(SessionContext);
  if (!value) throw new Error("Session is unavailable.");
  return value;
}

function homePath(session: Session) {
  if (session.app_role === "requester") return "/history";
  return "/users/many";
}

function RequireAuth({ manager, requester, children }: { manager?: boolean; requester?: boolean; children: ReactNode }) {
  const { session } = useSession();
  if (!session.signed_in) return <Navigate to="/" replace />;
  if (manager && !session.can_manage) return <Navigate to={homePath(session)} replace />;
  if (requester && !session.can_request) return <Navigate to={homePath(session)} replace />;
  return children;
}

type NavItem = [string, string, string];

function navigationFor(session: Session) {
  const license: NavItem = ["/license-activity", "License activity", "licenses"];
  if (session.app_role === "requester") {
    return [
      { label: "My workspace", items: [license, ["/history", "My activity", "history"], ["/request", "Request", "request"]] as NavItem[] },
    ];
  }
  return [
    { label: "Workspace", items: [["/", "Connection", "connection"], ["/users/many", "Find users", "users"], license, ["/search/items", "Search items", "items"], ["/search/groups", "Search groups", "groups"]] as NavItem[] },
    { label: "Administration", items: [["/types", "Roles & user types", "roles"], ["/extensions", "Extensions & licenses", "extensions"], ["/items", "Item ownership", "transfer"], ["/groups", "Group ownership", "transfer"], ["/history", "History", "history"], ["/request", "Request", "request"]] as NavItem[] },
  ];
}

function NavIcon({ name }: { name: string }) {
  const paths: Record<string, string> = {
    connection: "M8 3v4m8-4v4M6 7h12v3a6 6 0 0 1-12 0V7m6 9v5",
    users: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m18 0v-2a4 4 0 0 0-3-3.87M9 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8m8 .13a4 4 0 0 1 0 7.75",
    items: "M3 7h7l2 2h9v11H3V7m0 0V4h7l2 3",
    groups: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
    roles: "m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3m-4 9 3 3 5-6",
    extensions: "M4 4h6V2h4v2h6v6h2v4h-2v6h-6v2h-4v-2H4v-6H2v-4h2z",
    transfer: "M3 7h17m-4-4 4 4-4 4M21 17H4m4-4-4 4 4 4",
    history: "M12 8v5l3 2m6-2a9 9 0 1 1-9-9 9 9 0 0 1 9 9",
    request: "M4 4h16v12H5.17L4 17.17V4m4 4h8M8 12h5",
    licenses: "M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2M9 5a2 2 0 0 0 2 2h2a2 2 0 0 0 2-2M9 5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2m-6 9 2 2 4-4",
  };
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name] || paths.items} /></svg>;
}

function Shell() {
  const { session, setSession } = useSession();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const navigation = navigationFor(session);
  const current = navigation.flatMap(group => group.items).find(item => item[0] === pathname)?.[1] || "Member details";
  useEffect(() => { setMenuOpen(false); document.title = `${current} · ArcGIS Workspace`; }, [pathname, current]);

  async function onSignOut() {
    setSigningOut(true);
    setSession(await signOut().catch(() => emptySession));
    setSigningOut(false);
    navigate("/", { replace: true });
  }

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <aside className="sidebar">
        <div className="brand"><span className="brand-mark"><NavIcon name="groups" /></span><div>ArcGIS<span>Organization workspace</span></div>
          <button className="mobile-toggle" aria-label="Toggle navigation" aria-expanded={menuOpen} aria-controls="workspace-nav" onClick={() => setMenuOpen(!menuOpen)}>Menu</button>
        </div>
        <nav id="workspace-nav" className={`workspace-nav ${menuOpen ? "is-open" : ""}`} aria-label="Main navigation">
          {navigation.map((group) => (session.app_role === "requester" || group.label === "Workspace" || session.can_manage) && <div className="nav-group" key={group.label}>
            <p className="nav-label">{group.label}</p>
            {group.items.filter(([path]) => path === "/" ? !session.signed_in : session.signed_in).map(([path, label, icon]) => <NavLink key={path} to={path} end className={({ isActive }) => `nav-link ${isActive ? "is-active" : ""}`}><NavIcon name={icon} />{label}</NavLink>)}
          </div>)}
        </nav>
        <div className="sidebar-footer">
          <div className="sidebar-status">
            <span className={`status-dot ${session.signed_in ? "connected" : ""}`} />
            <div>{session.signed_in ? "Portal connected" : "Not connected"}<small>{session.signed_in ? session.organization : "Sign in to your organization"}</small></div>
          </div>
          {session.signed_in && (
            <button type="button" className="button-secondary sidebar-disconnect" disabled={signingOut} onClick={onSignOut}>
              {signingOut ? "Disconnecting…" : "Disconnect"}
            </button>
          )}
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar"><div className="breadcrumb">Workspace <span>/</span> <strong>{current}</strong></div>{session.signed_in ? <div className="account"><span className="avatar">{(session.full_name || session.account).slice(0, 1).toUpperCase()}</span><span className="account-name">{session.full_name || session.account}</span></div> : <span className="topbar-label">ArcGIS administration</span>}</header>
        <main id="main-content" tabIndex={-1} className="page-content"><Outlet /></main>
        <footer className="workspace-footer">ArcGIS organization workspace<span>Members · Content · Access</span></footer>
      </div>
    </div>
  );
}

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [people, setPeople] = useState<Person[]>([]);
  const [peopleLoading, setPeopleLoading] = useState(false);
  const [peopleError, setPeopleError] = useState("");

  const refreshPeople = useCallback(async () => {
    setPeopleLoading(true);
    setPeopleError("");
    try {
      const result = await getPeople();
      setPeople(result.people || []);
    } catch (exc) {
      setPeople([]);
      setPeopleError(exc instanceof ApiError ? exc.message : "Could not load members.");
      throw exc;
    } finally {
      setPeopleLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    getSession(controller.signal)
      .then(setSession)
      .catch(() => setSession(emptySession));
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!session?.signed_in || session.app_role === "requester") {
      setPeople([]);
      setPeopleError("");
      setPeopleLoading(false);
      return;
    }
    const controller = new AbortController();
    setPeopleLoading(true);
    setPeopleError("");
    getPeople(controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setPeople(result.people || []);
      })
      .catch((exc) => {
        if (controller.signal.aborted) return;
        setPeople([]);
        setPeopleError(exc instanceof ApiError ? exc.message : "Could not load members.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setPeopleLoading(false);
      });
    return () => controller.abort();
  }, [session?.signed_in, session?.app_role, session?.organization, session?.people_count]);

  const value = useMemo(
    () => (session ? { session, setSession, people, peopleLoading, peopleError, refreshPeople } : null),
    [session, people, peopleLoading, peopleError, refreshPeople],
  );

  if (!value) {
    return <p className="p-8 text-slate-500">Loading…</p>;
  }

  if (value.session.signed_in && value.session.app_role !== "requester" && value.session.people_ready === false) {
    return <p className="p-8 text-slate-500">Loading organization members…</p>;
  }

  const signedInHome = homePath(value.session);

  return (
    <SessionContext.Provider value={value}>
      <BrowserRouter>
        <Routes>
          <Route element={<Shell />}>
            <Route path="/" element={value.session.signed_in ? <Navigate to={signedInHome} replace /> : <ConnectionPage />} />
            <Route path="/users" element={<Navigate to="/users/many" replace />} />
            <Route path="/users/many" element={<RequireAuth><ManyUsersPage /></RequireAuth>} />
            <Route path="/search" element={<Navigate to="/search/items" replace />} />
            <Route path="/search/users" element={<Navigate to="/users/many" replace />} />
            <Route path="/search/items" element={<RequireAuth><SearchPage key="items" kind="items" /></RequireAuth>} />
            <Route path="/search/groups" element={<RequireAuth><SearchPage key="groups" kind="groups" /></RequireAuth>} />
            <Route path="/users/:username" element={<RequireAuth manager><MemberPage /></RequireAuth>} />
            <Route path="/types" element={<RequireAuth manager><CatalogPage /></RequireAuth>} />
            <Route path="/extensions" element={<RequireAuth manager><ExtensionsPage /></RequireAuth>} />
            <Route path="/items" element={<RequireAuth manager><OwnershipPage key="items" kind="items" /></RequireAuth>} />
            <Route path="/groups" element={<RequireAuth manager><OwnershipPage key="groups" kind="groups" /></RequireAuth>} />
            <Route path="/license-activity" element={<RequireAuth><LicenseActivityPage /></RequireAuth>} />
            <Route path="/history" element={<RequireAuth requester><HistoryPage /></RequireAuth>} />
            <Route path="/request" element={<RequireAuth requester><RequestPage /></RequireAuth>} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </SessionContext.Provider>
  );
}
