"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import {
  Activity,
  ArrowLeftRight,
  Bell,
  Bot,
  CheckSquare,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Compass,
  Cpu,
  Database,
  Droplets,
  FileCheck2,
  FileSpreadsheet,
  FlaskConical,
  Gauge,
  GitBranch,
  Inbox,
  LayoutDashboard,
  LogOut,
  Map as MapIcon,
  Menu,
  Moon,
  Search,
  Settings,
  ShieldAlert,
  Sun,
  UserCircle2,
  Waves,
  X,
} from "lucide-react";
import { LanguageSwitcher } from "@/components/language-switcher";
import { Button } from "@/components/ui/button";
import { apiClient, type Schemas } from "@/lib/api";
import { useAdminPortal } from "./AdminPortalContext";
import { ADMIN_NAV_SPECS, AdminCommandPalette } from "./AdminCommandPalette";
import { AdminTourModal } from "./AdminTourModal";
import { AdminLoadingSkeleton, AdminPermissionDenied, useLocaleFormatters } from "./AdminUiPrimitives";

const ICON_MAP: Record<string, React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>> = {
  overview: LayoutDashboard,
  map: MapIcon,
  network: GitBranch,
  water: Waves,
  demand: Droplets,
  optimizer: Cpu,
  allocations: CheckSquare,
  requests: Inbox,
  soil: FlaskConical,
  groundwater: Gauge,
  transfers: ArrowLeftRight,
  reports: FileSpreadsheet,
  imports: Database,
  audit: FileCheck2,
  settings: Settings,
};

export function AdminShell({ children }: { children: React.ReactNode }) {
  const {
    user,
    authChecked,
    authError,
    districts,
    scopeDistrictLgd,
    setScopeDistrictLgd,
    theme,
    toggleTheme,
    sseState,
    openPalette,
    setTourOpen,
    reloadUser,
  } = useAdminPortal();
  const t = useTranslations("adminPortal");
  const navT = useTranslations("nav");
  const pathname = usePathname();
  const router = useRouter();
  const { dateFmt } = useLocaleFormatters();

  const [collapsed, setCollapsed] = React.useState(false);
  const [mobileOpen, setMobileOpen] = React.useState(false);
  const [notifOpen, setNotifOpen] = React.useState(false);
  const [userMenuOpen, setUserMenuOpen] = React.useState(false);
  const [notifications, setNotifications] = React.useState<Schemas["NotificationItem"][]>([]);
  const [evalMessage, setEvalMessage] = React.useState<string | null>(null);

  React.useEffect(() => {
    setMobileOpen(false);
  }, [pathname]);

  React.useEffect(() => {
    if (!authChecked) return;
    if (!user && !authError) {
      router.replace(`/login?next=${encodeURIComponent(pathname || "/admin")}`);
      return;
    }
    if (user && user.role === "farmer") {
      router.replace("/farmer");
    }
  }, [authChecked, authError, pathname, router, user]);

  const loadNotifications = React.useCallback(async () => {
    if (!user || user.role === "farmer") return;
    try {
      const res = await apiClient.listNotifications();
      setNotifications(res.items);
    } catch {
      // Ignore background notification load failure
    }
  }, [user]);

  React.useEffect(() => {
    void loadNotifications();
  }, [loadNotifications, sseState.unreadNotifications]);

  async function handleSignOut() {
    setUserMenuOpen(false);
    try {
      await apiClient.logout();
    } catch {
      // Proceed to login even if the session has already expired or backend is offline
    } finally {
      window.location.replace("/login");
    }
  }

  async function handleMarkRead(id: string) {
    await apiClient.markNotificationRead(id);
    await loadNotifications();
  }

  async function handleEvaluateAlerts() {
    setEvalMessage(null);
    try {
      const res = await apiClient.evaluateAlertRules();
      setEvalMessage(t("notifications.evaluatedCount", { count: res.alerts_triggered.length }));
      await loadNotifications();
    } catch {
      setEvalMessage(t("notifications.evaluateError"));
    }
  }

  if (!authChecked) {
    return (
      <div className="q-admin-shell min-h-screen bg-[#04121F] p-8">
        <div className="mx-auto max-w-6xl space-y-6">
          <div className="h-12 w-64 animate-pulse rounded-xl bg-[#071A2C]" />
          <AdminLoadingSkeleton rows={5} />
        </div>
      </div>
    );
  }

  if (authError) {
    return (
      <div className="q-admin-shell flex min-h-screen items-center justify-center bg-[#04121F] p-6">
        <div className="q-panel max-w-md rounded-2xl border border-[#FFB454]/40 bg-[#071A2C] p-6 text-center">
          <ShieldAlert className="mx-auto h-8 w-8 text-[#FFB454]" aria-hidden="true" />
          <p className="mt-3 text-sm text-[#ECF6FA]">{authError}</p>
          <Button type="button" size="sm" className="mt-4" onClick={() => void reloadUser()}>
            {t("actions.retry")}
          </Button>
        </div>
      </div>
    );
  }

  if (!user || user.role === "farmer") {
    return <div className="q-admin-shell min-h-screen bg-[#04121F]" />;
  }

  const visibleNav = ADMIN_NAV_SPECS.filter((item) => item.roles.includes(user.role));
  const matchedSpec =
    ADMIN_NAV_SPECS.find((s) => s.href !== "/admin" && pathname?.startsWith(s.href)) ||
    ADMIN_NAV_SPECS[0];
  const isRouteAuthorized = matchedSpec.roles.includes(user.role);
  const unreadCount = Math.max(
    sseState.unreadNotifications,
    notifications.filter((n) => !n.read_at).length
  );

  return (
    <div className="q-admin-shell flex min-h-screen bg-[#04121F] text-[#ECF6FA]">
      {/* Mobile drawer backdrop */}
      {mobileOpen ? (
        <div
          className="fixed inset-0 z-40 bg-[#020A12]/75 lg:hidden"
          onClick={() => setMobileOpen(false)}
          aria-hidden="true"
        />
      ) : null}

      {/* Collapsible Left Rail Navigation */}
      <aside
        aria-label={t("nav.railAriaLabel")}
        className={`q-surface-rail fixed inset-y-0 left-0 z-50 flex flex-col border-r border-[#8FD6E8]/15 bg-[#051626] transition-all duration-200 lg:sticky lg:top-0 lg:h-screen ${
          mobileOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        } ${collapsed ? "w-[4.5rem]" : "w-64"}`}
      >
        <div className="flex h-16 items-center justify-between border-b border-[#8FD6E8]/15 px-3.5">
          <Link href="/admin" className="flex items-center gap-2.5 overflow-hidden">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-md border border-[#2DE2E6]/45 bg-[#071A2C] font-display text-lg font-semibold text-[#2DE2E6]">
              Q
            </span>
            {!collapsed ? (
              <div className="min-w-0">
                <span className="block truncate font-mono-tech text-xs font-semibold tracking-[0.16em] text-[#ECF6FA]">
                  {navT("brand")}
                </span>
                <span className="block truncate font-mono-tech text-[9px] uppercase tracking-wider text-[#9BB4C7]">
                  {t("header.adminPortalTag")}
                </span>
              </div>
            ) : null}
          </Link>
          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? t("nav.expandRail") : t("nav.collapseRail")}
            className="hidden rounded-md p-1 text-[#9BB4C7] hover:bg-[#0B243B] hover:text-[#ECF6FA] lg:inline-flex"
          >
            {collapsed ? (
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            ) : (
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            aria-label={t("actions.close")}
            className="rounded-md p-1 text-[#9BB4C7] hover:text-[#ECF6FA] lg:hidden"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <nav className="flex-1 space-y-1 overflow-y-auto px-2.5 py-3" aria-label={t("nav.sectionMenu")}>
          {visibleNav.map((item) => {
            const active =
              item.href === "/admin"
                ? pathname === "/admin"
                : Boolean(pathname?.startsWith(item.href));
            const IconComp = ICON_MAP[item.id] || LayoutDashboard;
            return (
              <Link
                key={item.id}
                href={item.href}
                title={collapsed ? t(item.labelKey) : undefined}
                className={`group relative flex items-center gap-3 rounded-lg px-2.5 py-2 text-xs transition-colors ${
                  active
                    ? "bg-[#2DE2E6]/15 font-medium text-[#2DE2E6]"
                    : "text-[#A5BED0] hover:bg-[#0B243B]/75 hover:text-[#ECF6FA]"
                }`}
              >
                {active ? (
                  <span
                    aria-hidden="true"
                    className="q-nav-ripple absolute left-0 top-1.5 bottom-1.5 w-1 rounded-r-full bg-[#2DE2E6]"
                  />
                ) : null}
                <IconComp className="h-4 w-4 shrink-0" aria-hidden={true} />
                {!collapsed ? <span className="truncate">{t(item.labelKey)}</span> : null}
                {!collapsed && item.id === "allocations" && sseState.pendingApprovals > 0 ? (
                  <span className="ml-auto rounded-full bg-[#FFB454]/20 px-1.5 py-0.5 font-mono-tech text-[10px] text-[#FFB454]">
                    {sseState.pendingApprovals}
                  </span>
                ) : null}
              </Link>
            );
          })}
        </nav>

        <div className="space-y-2 border-t border-[#8FD6E8]/15 p-3">
          <Link
            href="/"
            className="flex items-center justify-center rounded-lg border border-[#8FD6E8]/20 px-2.5 py-1.5 font-mono-tech text-[10px] uppercase tracking-wider text-[#9BB4C7] hover:border-[#2DE2E6]/45 hover:text-[#2DE2E6]"
          >
            {collapsed ? "AP" : t("nav.publicLanding")}
          </Link>
          {!collapsed ? (
            <div className="flex items-center justify-between px-1 font-mono-tech text-[10px] text-[#7696AF]">
              <span>Q-WATER AP</span>
              <span>v0.4.0</span>
            </div>
          ) : null}
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Sticky Operational Top Utility Bar */}
        <header className="sticky top-0 z-30 border-b border-[#8FD6E8]/15 bg-[#04121F]/90 backdrop-blur-lg">
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 sm:px-6">
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={() => setMobileOpen(true)}
                aria-label={t("nav.openMenu")}
                className="rounded-lg border border-[#8FD6E8]/20 p-2 text-[#ECF6FA] lg:hidden"
              >
                <Menu className="h-4 w-4" aria-hidden="true" />
              </button>

              {/* District / Project Scope Selector */}
              <div className="flex items-center gap-2">
                <label htmlFor="admin-scope-select" className="sr-only">
                  {t("header.scopeLabel")}
                </label>
                <select
                  id="admin-scope-select"
                  value={scopeDistrictLgd ?? ""}
                  disabled={(user.district_scopes ?? []).length === 1}
                  onChange={(e) => {
                    const val = e.target.value;
                    setScopeDistrictLgd(val ? Number(val) : undefined);
                  }}
                  className="rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] px-2.5 py-1.5 font-mono-tech text-xs text-[#ECF6FA]"
                >
                  {(user.district_scopes ?? []).length === 0 ? (
                    <option value="">{t("header.allAndhraPradesh")}</option>
                  ) : null}
                  {districts.map((d) => (
                    <option key={d.lgd_code} value={d.lgd_code}>
                      {d.name_en} ({d.lgd_code})
                    </option>
                  ))}
                </select>
              </div>

              {sseState.activeRuns.length > 0 ? (
                <Link
                  href="/admin/optimizer"
                  className="hidden items-center gap-1.5 rounded-full border border-[#2DE2E6]/40 bg-[#2DE2E6]/10 px-2.5 py-1 font-mono-tech text-[10px] text-[#2DE2E6] sm:inline-flex"
                >
                  <Activity className="h-3 w-3 animate-pulse" aria-hidden="true" />
                  <span>
                    {t("header.runningJobs", { count: sseState.activeRuns.length })}
                  </span>
                </Link>
              ) : null}
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => openPalette("assistant")}
                aria-label="Open Read-Only Official AI Assistant"
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#2DE2E6]/35 bg-[#2DE2E6]/10 px-2.5 py-1.5 text-xs font-medium text-[#2DE2E6] hover:bg-[#2DE2E6]/20"
              >
                <Bot className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="sr-only sm:not-sr-only">AI Assistant</span>
              </button>

              <button
                type="button"
                onClick={() => openPalette("search")}
                title={t("palette.openButton")}
                className="inline-flex items-center gap-2 rounded-lg border border-[#8FD6E8]/20 bg-[#071A2C]/80 px-2.5 py-1.5 text-xs text-[#9BB4C7] hover:border-[#2DE2E6]/50 hover:text-[#ECF6FA]"
              >
                <Search className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="sr-only md:not-sr-only">{t("palette.shortLabel")}</span>
                <kbd
                  aria-hidden="true"
                  className="hidden rounded border border-[#8FD6E8]/25 px-1 font-mono-tech text-[10px] sm:inline"
                >
                  ⌘K
                </kbd>
              </button>

              <button
                type="button"
                onClick={toggleTheme}
                aria-label={theme === "dark" ? t("header.switchLight") : t("header.switchDark")}
                title={theme === "dark" ? t("header.switchLight") : t("header.switchDark")}
                className="rounded-lg border border-[#8FD6E8]/20 bg-[#071A2C]/80 p-2 text-[#A5BED0] hover:border-[#2DE2E6]/50 hover:text-[#2DE2E6]"
              >
                {theme === "dark" ? (
                  <Sun className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Moon className="h-4 w-4" aria-hidden="true" />
                )}
              </button>

              <LanguageSwitcher compact />

              {/* Live Notifications Bell */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => {
                    setNotifOpen((o) => !o);
                    setUserMenuOpen(false);
                  }}
                  aria-label={t("notifications.bellAriaLabel")}
                  className="relative rounded-lg border border-[#8FD6E8]/20 bg-[#071A2C]/80 p-2 text-[#A5BED0] hover:border-[#2DE2E6]/50 hover:text-[#2DE2E6]"
                >
                  <Bell className="h-4 w-4" aria-hidden="true" />
                </button>
                {unreadCount > 0 ? (
                  <span
                    aria-hidden="true"
                    className="pointer-events-none absolute -right-1 -top-1 grid h-4 min-w-[1rem] place-items-center rounded-full bg-[#FFB454] px-1 font-mono-tech text-[10px] font-bold text-[#04121F]"
                  >
                    {unreadCount}
                  </span>
                ) : null}
                {notifOpen ? (
                  <div
                    role="region"
                    aria-label={t("notifications.drawerTitle")}
                    className="q-panel absolute right-0 mt-2 w-80 rounded-xl border border-[#8FD6E8]/25 bg-[#071A2C] p-3 shadow-2xl z-50"
                  >
                    <div className="flex items-center justify-between border-b border-[#8FD6E8]/15 pb-2">
                      <span className="font-mono-tech text-xs font-semibold text-[#ECF6FA]">
                        {t("notifications.drawerTitle")}
                      </span>
                      <button
                        type="button"
                        onClick={() => void handleEvaluateAlerts()}
                        className="font-mono-tech text-[10px] text-[#2DE2E6] hover:underline"
                      >
                        {t("notifications.evaluateNow")}
                      </button>
                    </div>
                    {evalMessage ? (
                      <p className="mt-2 font-mono-tech text-[10px] text-[#7BD389]">{evalMessage}</p>
                    ) : null}
                    <div className="mt-2 max-h-64 space-y-2 overflow-y-auto">
                      {notifications.length === 0 ? (
                        <p className="py-4 text-center text-xs text-[#9BB4C7]">
                          {t("notifications.empty")}
                        </p>
                      ) : (
                        notifications.slice(0, 12).map((n) => (
                          <div
                            key={n.id}
                            className={`rounded-lg border p-2.5 text-xs ${
                              n.read_at
                                ? "border-[#8FD6E8]/10 bg-[#04121F]/40 opacity-75"
                                : "border-[#FFB454]/35 bg-[#FFB454]/10"
                            }`}
                          >
                            <p className="font-medium text-[#ECF6FA]">{n.title}</p>
                            <p className="mt-1 text-[11px] text-[#9BB4C7]">{n.body}</p>
                            <div className="mt-1.5 flex items-center justify-between font-mono-tech text-[10px] text-[#9BB4C7]">
                              <span>{dateFmt.format(new Date(n.created_at))}</span>
                              {!n.read_at ? (
                                <button
                                  type="button"
                                  onClick={() => void handleMarkRead(n.id)}
                                  className="text-[#2DE2E6] hover:underline"
                                >
                                  {t("notifications.markRead")}
                                </button>
                              ) : null}
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                ) : null}
              </div>

              {/* User Menu */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => {
                    setUserMenuOpen((o) => !o);
                    setNotifOpen(false);
                  }}
                  className="inline-flex items-center gap-2 rounded-lg border border-[#8FD6E8]/20 bg-[#071A2C]/80 px-2.5 py-1.5 text-xs text-[#ECF6FA] hover:border-[#2DE2E6]/50"
                >
                  <UserCircle2 className="h-4 w-4 text-[#2DE2E6]" aria-hidden="true" />
                  <span className="hidden max-w-[120px] truncate sm:inline">{user.full_name}</span>
                  <ChevronDown className="h-3.5 w-3.5 text-[#9BB4C7]" aria-hidden="true" />
                </button>
                {userMenuOpen ? (
                  <div className="q-panel absolute right-0 mt-2 w-60 rounded-xl border border-[#8FD6E8]/25 bg-[#071A2C] p-2 shadow-2xl z-50">
                    <div className="border-b border-[#8FD6E8]/15 px-3 py-2">
                      <p className="truncate text-xs font-semibold text-[#ECF6FA]">{user.full_name}</p>
                      <p className="truncate font-mono-tech text-[10px] text-[#2DE2E6]">{user.role}</p>
                    </div>
                    <div className="mt-1 space-y-1">
                      <Link
                        href="/profile"
                        onClick={() => setUserMenuOpen(false)}
                        className="flex items-center gap-2 rounded-lg px-3 py-2 text-xs text-[#ECF6FA] hover:bg-[#0B243B]"
                      >
                        <UserCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>{t("header.profileSecurity")}</span>
                      </Link>
                      <button
                        type="button"
                        onClick={() => {
                          setUserMenuOpen(false);
                          setTourOpen(true);
                        }}
                        className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-xs text-[#ECF6FA] hover:bg-[#0B243B]"
                      >
                        <Compass className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>{t("header.replayTour")}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleSignOut()}
                        className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-xs text-[#FFB454] hover:bg-[#0B243B]"
                      >
                        <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>{t("header.signOut")}</span>
                      </button>
                    </div>
                  </div>
                ) : null}
              </div>
            </div>
          </div>

          {/* Persistent Governance & Provenance Notice */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#8FD6E8]/10 bg-[#071A2C]/65 px-4 py-1.5 text-[11px] sm:px-6">
            <p className="font-mono-tech text-[#FFB454]">{t("notices.humanControl")}</p>
            <div className="flex items-center gap-2">
              {user.is_demo ? (
                <span className="rounded-full border border-[#FFB454]/45 bg-[#FFB454]/10 px-2 py-0.5 font-mono-tech text-[10px] uppercase tracking-wider text-[#FFB454]">
                  {t("provenance.demoWorkspace")}
                </span>
              ) : null}
              <span className="font-mono-tech text-[10px] text-[#7BD389]">
                {sseState.connected ? t("header.sseLive") : t("header.sseStandby")}
              </span>
            </div>
          </div>
        </header>

        <main className="min-w-0 flex-1 p-4 sm:p-6">
          {isRouteAuthorized ? (
            children
          ) : (
            <AdminPermissionDenied role={user.role} section={t(matchedSpec.labelKey)} />
          )}
        </main>
      </div>

      <AdminCommandPalette />
      <AdminTourModal />
    </div>
  );
}
