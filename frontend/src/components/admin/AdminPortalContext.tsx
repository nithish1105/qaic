"use client";

import * as React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError, apiClient, type AuthUserSummary, type RegionSummary } from "@/lib/api";

export type AdminTheme = "dark" | "light";

export interface SseLiveState {
  connected: boolean;
  unreadNotifications: number;
  pendingApprovals: number;
  activeRuns: Array<{ id: string; run_code: string; status: string; progress_pct: number }>;
  lastTickAt: string | null;
}

export interface AdminPortalContextValue {
  user: AuthUserSummary | null;
  authChecked: boolean;
  authError: string | null;
  districts: RegionSummary[];
  scopeDistrictLgd: number | undefined;
  setScopeDistrictLgd: (code: number | undefined) => void;
  theme: AdminTheme;
  toggleTheme: () => void;
  sseState: SseLiveState;
  paletteOpen: boolean;
  setPaletteOpen: (open: boolean) => void;
  paletteMode: "search" | "assistant";
  setPaletteMode: (mode: "search" | "assistant") => void;
  openPalette: (mode?: "search" | "assistant") => void;
  tourOpen: boolean;
  setTourOpen: (open: boolean) => void;
  reloadUser: () => Promise<void>;
}

const InsideAdminShellContext = React.createContext<boolean>(false);
const AdminPortalContext = React.createContext<AdminPortalContextValue | null>(null);

export function useInsideAdminShell(): boolean {
  return React.useContext(InsideAdminShellContext);
}

export function useAdminPortal(): AdminPortalContextValue {
  const ctx = React.useContext(AdminPortalContext);
  if (!ctx) {
    throw new Error("useAdminPortal must be used inside AdminPortalProviders");
  }
  return ctx;
}

const DEFAULT_SSE: SseLiveState = {
  connected: false,
  unreadNotifications: 0,
  pendingApprovals: 0,
  activeRuns: [],
  lastTickAt: null,
};

export function AdminPortalProviders({ children }: { children: React.ReactNode }) {
  const [queryClient] = React.useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 20_000,
            retry: 1,
            refetchOnWindowFocus: false,
          },
        },
      })
  );

  const [user, setUser] = React.useState<AuthUserSummary | null>(null);
  const [authChecked, setAuthChecked] = React.useState(false);
  const [authError, setAuthError] = React.useState<string | null>(null);
  const [districts, setDistricts] = React.useState<RegionSummary[]>([]);
  const [scopeDistrictLgd, setScopeDistrictLgdState] = React.useState<number | undefined>(undefined);
  const [theme, setTheme] = React.useState<AdminTheme>("dark");
  const [sseState, setSseState] = React.useState<SseLiveState>(DEFAULT_SSE);
  const [paletteOpen, setPaletteOpen] = React.useState(false);
  const [paletteMode, setPaletteMode] = React.useState<"search" | "assistant">("search");
  const [tourOpen, setTourOpen] = React.useState(false);

  const openPalette = React.useCallback((mode: "search" | "assistant" = "search") => {
    setPaletteMode(mode);
    setPaletteOpen(true);
  }, []);

  // Restore theme preference strictly while inside /admin shell
  React.useEffect(() => {
    try {
      const saved = window.localStorage.getItem("qwater_admin_theme");
      if (saved === "light" || saved === "dark") {
        setTheme(saved);
        document.documentElement.dataset.theme = saved;
      } else {
        document.documentElement.dataset.theme = "dark";
      }
    } catch {
      document.documentElement.dataset.theme = "dark";
    }
    return () => {
      delete document.documentElement.dataset.theme;
    };
  }, []);

  const toggleTheme = React.useCallback(() => {
    setTheme((prev) => {
      const next: AdminTheme = prev === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      try {
        window.localStorage.setItem("qwater_admin_theme", next);
      } catch {
        // Ignore storage errors
      }
      return next;
    });
  }, []);

  const reloadUser = React.useCallback(async () => {
    setAuthError(null);
    try {
      const me = await apiClient.getMe();
      setUser(me);
      if (me.role !== "farmer") {
        const dRes = await apiClient.listDistricts().catch(() => ({ items: [], total: 0, scoped: false }));
        setDistricts(dRes.items);
        if ((me.district_scopes ?? []).length > 0) {
          setScopeDistrictLgdState((me.district_scopes ?? [])[0]);
        }
        try {
          const tourKey = `qwater_tour_done_${me.role}_${me.id}`;
          if (!window.localStorage.getItem(tourKey)) {
            setTourOpen(true);
          }
        } catch {
          // Ignore storage unavailability
        }
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setUser(null);
      } else {
        setAuthError(err instanceof Error ? err.message : "Failed to verify portal session");
      }
    } finally {
      setAuthChecked(true);
    }
  }, []);

  React.useEffect(() => {
    void reloadUser();
  }, [reloadUser]);

  const setScopeDistrictLgd = React.useCallback(
    (code: number | undefined) => {
      const scopes = user?.district_scopes ?? [];
      if (scopes.length > 0) {
        if (code === undefined || !scopes.includes(code)) {
          setScopeDistrictLgdState(scopes[0]);
          return;
        }
      }
      setScopeDistrictLgdState(code);
    },
    [user]
  );

  // Global Cmd/Ctrl + K Command Palette shortcut
  React.useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  // Server-Sent Events stream for unread alerts, running optimization jobs & approvals badge
  React.useEffect(() => {
    if (!user || user.role === "farmer") return;
    let es: EventSource | null = null;
    try {
      es = new EventSource(apiClient.eventsStreamUrl(), { withCredentials: true });
      es.addEventListener("portal_tick", (evt: MessageEvent) => {
        try {
          const data = JSON.parse(evt.data) as {
            timestamp?: string;
            unread_notifications?: number;
            pending_approvals?: number;
            active_runs?: Array<{ id: string; run_code: string; status: string; progress_pct: number }>;
          };
          setSseState({
            connected: true,
            unreadNotifications: data.unread_notifications ?? 0,
            pendingApprovals: data.pending_approvals ?? 0,
            activeRuns: data.active_runs ?? [],
            lastTickAt: data.timestamp ?? null,
          });
        } catch {
          // Ignore malformed frame
        }
      });
      es.onerror = () => {
        setSseState((prev) => ({ ...prev, connected: false }));
      };
    } catch {
      setSseState((prev) => ({ ...prev, connected: false }));
    }
    return () => {
      es?.close();
    };
  }, [user]);

  const value: AdminPortalContextValue = React.useMemo(
    () => ({
      user,
      authChecked,
      authError,
      districts,
      scopeDistrictLgd,
      setScopeDistrictLgd,
      theme,
      toggleTheme,
      sseState,
      paletteOpen,
      setPaletteOpen,
      paletteMode,
      setPaletteMode,
      openPalette,
      tourOpen,
      setTourOpen,
      reloadUser,
    }),
    [
      user,
      authChecked,
      authError,
      districts,
      scopeDistrictLgd,
      setScopeDistrictLgd,
      theme,
      toggleTheme,
      sseState,
      paletteOpen,
      paletteMode,
      openPalette,
      tourOpen,
      reloadUser,
    ]
  );

  return (
    <InsideAdminShellContext.Provider value={true}>
      <QueryClientProvider client={queryClient}>
        <AdminPortalContext.Provider value={value}>{children}</AdminPortalContext.Provider>
      </QueryClientProvider>
    </InsideAdminShellContext.Provider>
  );
}
