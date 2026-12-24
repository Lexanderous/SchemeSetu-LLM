import { ClipboardList, Compass, FileText, GitBranch, LayoutDashboard, ListChecks, MessageSquareText, Menu, Moon, Settings2, Sun, UserRound } from "lucide-react";
import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router";
import { Empty, Skeleton } from "./components/ui";
import { LANGUAGES, useI18n } from "./lib/i18n";
import { useApp } from "./lib/store";
import type { Lang } from "./lib/types";
import { Account } from "./pages/Account";
import { Applications, ApplicationPage } from "./pages/Applications";
import { AssistantPage } from "./pages/Assistant";
import { Dashboard } from "./pages/Dashboard";
import { Discover } from "./pages/Discover";
import { Documents } from "./pages/Documents";
import { Explain } from "./pages/Explain";
import { Landing } from "./pages/Landing";
import { ProfilePage } from "./pages/Profile";
import { Results } from "./pages/Results";
import { SchemePage } from "./pages/Scheme";
import { Start } from "./pages/Start";

const Admin = lazy(() => import("./pages/Admin"));

export function Preferences() {
  const { lang, setLang, t } = useI18n();
  const { dark, toggleTheme } = useApp();
  return (
    <>
      <label className="sr" htmlFor="lang">
        {t("common.language")}
      </label>
      <select id="lang" value={lang} onChange={(e) => setLang(e.target.value as Lang)}>
        {Object.entries(LANGUAGES).map(([id, name]) => (
          <option key={id} value={id} lang={id}>
            {name}
          </option>
        ))}
      </select>
      <button className="icon-btn" onClick={toggleTheme} aria-label={t("common.theme")} title={t("common.theme")}>
        {dark ? <Sun size={19} aria-hidden /> : <Moon size={19} aria-hidden />}
      </button>
    </>
  );
}

export function Brand() {
  return (
    <Link className="brand" to="/">
      <img src="./favicon.svg" alt="" /> SchemeSetu
    </Link>
  );
}

function Shell({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  const { user } = useApp();
  const items = [
    { to: "/dashboard", key: "dashboard", icon: LayoutDashboard },
    { to: "/schemes", key: "discover", icon: Compass },
    { to: "/results", key: "results", icon: ListChecks },
    { to: "/assistant", key: "assistant", icon: MessageSquareText },
    { to: "/documents", key: "documents", icon: FileText },
    { to: "/applications", key: "applications", icon: ClipboardList },
    { to: "/explain", key: "explain", icon: GitBranch },
    { to: "/profile", key: "profile", icon: UserRound },
  ];
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  const staff = user?.role === "admin" || user?.role === "reviewer";
  return (
    <div className="shell">
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>
        {t("l.skip")}
      </a>
      {open && <div className="scrim" onClick={() => setOpen(false)} />}
      <aside id="menu" className={`sidebar ${open ? "open" : ""}`}>
        <Brand />
        <nav className="nav" aria-label="Main">
          {items.map(({ to, key, icon: Icon }) => (
            <NavLink key={to} to={to}>
              <Icon size={18} aria-hidden /> {t(`nav.${key}`)}
            </NavLink>
          ))}
          {staff && (
            <NavLink to="/admin">
              <Settings2 size={18} aria-hidden /> {t("nav.admin")}
            </NavLink>
          )}
        </nav>
      </aside>
      <div>
        <header className="topbar">
          <button className="icon-btn" data-mobile aria-expanded={open} aria-controls="menu" aria-label={t("nav.menu")} onClick={() => setOpen(true)}>
            <Menu size={21} aria-hidden />
          </button>
          <div className="grow" />
          <Preferences />
          <Link className="btn quiet sm" to="/account">
            {user && !user.is_guest ? user.name || user.email : t("nav.account")}
          </Link>
        </header>
        <main id="main" tabIndex={-1} style={{ outline: 0 }}>
          {children}
        </main>
      </div>
      <nav className="bottom-nav" aria-label="Main">
        {[items[0], items[1], items[3], items[4], items[5]].map(({ to, key, icon: Icon }) => (
          <NavLink key={to} to={to}>
            <Icon size={20} aria-hidden />
            <span>{t(`nav.${key}`)}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  );
}

export function App() {
  const { ready } = useApp();
  const { pathname } = useLocation();
  const first = useRef(true);
  useEffect(() => {
    window.scrollTo(0, 0);
    if (!first.current) document.getElementById("main")?.focus({ preventScroll: true });
    first.current = false;
  }, [pathname]);
  if (!ready) return <div className="page"><Skeleton lines={5} height={30} /></div>;
  if (pathname === "/") return <Landing />;
  return (
    <Shell>
      <Suspense fallback={<div className="page"><Skeleton lines={6} /></div>}>
        <Routes>
          <Route path="/start" element={<Start />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/schemes" element={<Discover />} />
          <Route path="/schemes/:id" element={<SchemePage />} />
          <Route path="/results" element={<Results />} />
          <Route path="/assistant" element={<AssistantPage />} />
          <Route path="/assistant/:id" element={<AssistantPage />} />
          <Route path="/documents" element={<Documents />} />
          <Route path="/applications" element={<Applications />} />
          <Route path="/applications/:id" element={<ApplicationPage />} />
          <Route path="/explain" element={<Explain />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/account" element={<Account />} />
          <Route path="/admin" element={<Admin />} />
          <Route path="/admin/:tab" element={<Admin />} />
          <Route path="*" element={<div className="page"><Empty icon={Compass} title="This page does not exist"><Link className="btn" to="/dashboard">Go to the dashboard</Link></Empty></div>} />
        </Routes>
      </Suspense>
    </Shell>
  );
}
