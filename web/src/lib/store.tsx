import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ApiError, get, patch, post } from "./api";
import { useI18n } from "./i18n";
import type { CatalogMeta, Lang, User } from "./types";

/* ---- data loading ---- */

export interface Loaded<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => Promise<void>;
  setData: (d: T) => void;
}

/** Load once per key. A reload keeps the old data on screen until the new data arrives. */
export function useLoad<T>(path: string | null): Loaded<T> {
  const [state, setState] = useState<{ key: string | null; data: T | null; error: string | null; loading: boolean }>({
    key: path,
    data: null,
    error: null,
    loading: path !== null,
  });
  const latest = useRef(path);
  latest.current = path;
  // Reads the path when called, not when created: an upload that starts before the guest session exists must still
  // refresh the list afterwards.
  const load = useCallback(async () => {
    const path = latest.current;
    if (path === null) return;
    setState((s) => ({ key: path, data: s.key === path ? s.data : null, error: null, loading: true }));
    try {
      const data = await get<T>(path);
      if (latest.current === path) setState({ key: path, data, error: null, loading: false });
    } catch (e) {
      if (latest.current === path) setState((s) => ({ ...s, error: (e as Error).message, loading: false }));
    }
  }, []);
  useEffect(() => void load(), [load, path]);
  const setData = useCallback((data: T) => setState((s) => ({ ...s, data })), []);
  return { data: state.key === path ? state.data : null, error: state.error, loading: state.loading, reload: load, setData };
}

/* ---- session, toasts, theme ---- */

interface Toast {
  id: number;
  text: string;
  bad: boolean;
}

interface App {
  user: User | null;
  ready: boolean;
  meta: CatalogMeta | null;
  setUser: (u: User | null) => void;
  /** Make sure there is a session before saving anything; starts a guest session when there is none. */
  ensureUser: () => Promise<User>;
  toast: (text: string, bad?: boolean) => void;
  /** Run an action and report a failure as a toast. Returns undefined when it failed. */
  attempt: <T>(fn: () => Promise<T>, done?: string) => Promise<T | undefined>;
  dark: boolean;
  toggleTheme: () => void;
}

const Context = createContext<App | null>(null);

export function useApp(): App {
  const app = useContext(Context);
  if (!app) throw new Error("useApp outside AppProvider");
  return app;
}

export function AppProvider({ children }: { children: ReactNode }) {
  const { lang, setLang } = useI18n();
  const [user, setUserState] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const [meta, setMeta] = useState<CatalogMeta | null>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [dark, setDark] = useState(
    () => (localStorage.getItem("ss-theme") ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark",
  );
  const next = useRef(1);
  const guest = useRef<Promise<User> | null>(null);

  const toast = useCallback((text: string, bad = false) => {
    const id = next.current++;
    setToasts((all) => [...all.slice(-2), { id, text, bad }]);
    setTimeout(() => setToasts((all) => all.filter((x) => x.id !== id)), bad ? 7000 : 4000);
  }, []);
  const setUser = useCallback((u: User | null) => {
    guest.current = null;
    setUserState(u);
  }, []);

  useEffect(() => {
    get<User | null>("/me")
      .then((u) => {
        setUserState(u);
        if (u && !localStorage.getItem("ss-lang")) setLang(u.language);
      })
      .catch(() => undefined)
      .finally(() => setReady(true));
    get<CatalogMeta>("/catalog/meta").then(setMeta).catch(() => undefined);
  }, [setLang]);

  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    localStorage.setItem("ss-theme", dark ? "dark" : "light");
  }, [dark]);

  useEffect(() => {
    if (user && user.language !== lang)
      patch<User>("/me", { language: lang as Lang }).then(setUserState).catch(() => undefined);
  }, [lang, user]);

  const ensureUser = useCallback(async () => {
    if (user) return user;
    guest.current ??= post<User>("/auth/guest", { language: lang }).then((u) => {
      setUserState(u);
      return u;
    });
    try {
      return await guest.current;
    } catch (e) {
      guest.current = null;
      throw e;
    }
  }, [user, lang]);

  const attempt = useCallback(
    async <T,>(fn: () => Promise<T>, done?: string) => {
      try {
        const out = await fn();
        if (done) toast(done);
        return out;
      } catch (e) {
        toast(e instanceof ApiError ? e.message : String(e), true);
        return undefined;
      }
    },
    [toast],
  );

  const value = useMemo<App>(
    () => ({ user, ready, meta, setUser, ensureUser, toast, attempt, dark, toggleTheme: () => setDark((d) => !d) }),
    [user, ready, meta, setUser, ensureUser, toast, attempt, dark],
  );
  return (
    <Context value={value}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((x) => (
          <div key={x.id} className={`toast ${x.bad ? "bad" : ""}`}>
            {x.text}
          </div>
        ))}
      </div>
    </Context>
  );
}
