"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import {
  Bell,
  Contrast,
  Droplets,
  Home,
  LogOut,
  Map as MapIcon,
  Mic,
  PlusCircle,
  Settings,
  Type,
  Wifi,
  WifiOff,
} from "lucide-react";
import dynamic from "next/dynamic";
import { LOCALE_META, LOCALES, type Locale } from "@/i18n/config";
import { apiClient, type AuthUserSummary } from "@/lib/api";
import { registerFarmerServiceWorker } from "@/lib/pwa/farmerOfflineStore";

const FarmerVoiceAssistant = dynamic(
  () => import("@/components/assistant/FarmerVoiceAssistant").then((m) => m.FarmerVoiceAssistant),
  { ssr: false }
);

interface FarmerShellProps {
  user: AuthUserSummary | null;
  unreadCount?: number;
  offlineSince?: string | null;
  pendingDraftCount?: number;
  onSyncPending?: () => void;
  onPrefsChanged?: (prefs: { large_text: boolean; high_contrast: boolean }) => void;
  children: React.ReactNode;
}

export function FarmerShell({
  user,
  unreadCount = 0,
  offlineSince = null,
  pendingDraftCount = 0,
  onSyncPending,
  onPrefsChanged,
  children,
}: FarmerShellProps) {
  const t = useTranslations("farmerPortal");
  const locale = useLocale() as Locale;
  const pathname = usePathname();
  const router = useRouter();

  const [isOnline, setIsOnline] = React.useState(true);
  const [largeText, setLargeText] = React.useState<boolean>(
    Boolean((user?.accessibility_prefs as { large_text?: boolean } | undefined)?.large_text)
  );
  const [highContrast, setHighContrast] = React.useState<boolean>(
    Boolean((user?.accessibility_prefs as { high_contrast?: boolean } | undefined)?.high_contrast)
  );
  const [switchingLang, setSwitchingLang] = React.useState(false);

  React.useEffect(() => {
    registerFarmerServiceWorker();
    setIsOnline(typeof navigator !== "undefined" ? navigator.onLine : true);
    const onUp = () => setIsOnline(true);
    const onDown = () => setIsOnline(false);
    window.addEventListener("online", onUp);
    window.addEventListener("offline", onDown);
    return () => {
      window.removeEventListener("online", onUp);
      window.removeEventListener("offline", onDown);
    };
  }, []);

  React.useEffect(() => {
    if (typeof document !== "undefined" && !document.title.trim()) {
      document.title = "Q-WATER AP — Farmer Village Portal";
    }
  });

  React.useEffect(() => {
    const acc = user?.accessibility_prefs as { large_text?: boolean; high_contrast?: boolean } | undefined;
    if (acc) {
      if (typeof acc.large_text === "boolean") setLargeText(acc.large_text);
      if (typeof acc.high_contrast === "boolean") setHighContrast(acc.high_contrast);
    }
  }, [user]);

  async function toggleAccessibility(kind: "large_text" | "high_contrast") {
    const next = {
      large_text: kind === "large_text" ? !largeText : largeText,
      high_contrast: kind === "high_contrast" ? !highContrast : highContrast,
    };
    setLargeText(next.large_text);
    setHighContrast(next.high_contrast);
    onPrefsChanged?.(next);
    if (user && isOnline) {
      await apiClient.updateFarmerProfile({ accessibility_prefs: next }).catch(() => undefined);
    }
  }

  async function switchLocale(nextLoc: Locale) {
    if (switchingLang || nextLoc === locale) return;
    setSwitchingLang(true);
    try {
      await fetch("/api/locale", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ locale: nextLoc }),
      });
      if (user && isOnline) {
        await apiClient.updateFarmerProfile({ preferred_locale: nextLoc }).catch(() => undefined);
      }
      router.refresh();
    } finally {
      setSwitchingLang(false);
    }
  }

  async function handleLogout() {
    await apiClient.logout().catch(() => undefined);
    window.location.replace("/login");
  }

  const navItems = [
    { href: "/farmer", label: t("nav.home"), icon: Home, active: pathname === "/farmer" },
    {
      href: "/farmer/request",
      label: t("nav.request"),
      icon: PlusCircle,
      active: pathname.startsWith("/farmer/request"),
    },
    {
      href: "/farmer/notifications",
      label: t("nav.notices"),
      icon: Bell,
      active: pathname.startsWith("/farmer/notifications"),
      badge: unreadCount,
    },
    {
      href: "/farmer/privacy",
      label: t("nav.privacy"),
      icon: Settings,
      active: pathname.startsWith("/farmer/privacy"),
    },
  ];

  return (
    <div
      className={`min-h-screen bg-[#04121F] pb-24 text-[#ECF6FA] ${
        largeText ? "q-farmer-large-text" : ""
      } ${highContrast ? "q-farmer-high-contrast" : ""}`}
    >
      {/* Compact Sticky Header designed cleanly at 360px+ */}
      <header className="sticky top-0 z-40 border-b border-[#8FD6E8]/20 bg-[#04121F]/95 backdrop-blur-md">
        <div className="mx-auto flex max-w-2xl flex-wrap items-center justify-between gap-2 px-3 py-2 sm:flex-nowrap sm:px-5">
          <Link href="/farmer" className="order-1 flex min-w-0 items-center gap-2">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-[#2DE2E6]/45 bg-[#071A2C] font-display text-base font-bold text-[#2DE2E6]">
              Q
            </span>
            <div className="leading-tight">
              <span className="block font-mono-tech text-xs font-semibold tracking-wider text-[#ECF6FA]">
                Q-WATER AP
              </span>
              <span className="flex items-center gap-1 text-[10px] text-[#7BD389]">
                {isOnline ? (
                  <>
                    <Wifi className="h-2.5 w-2.5" aria-hidden="true" />
                    <span>Online</span>
                  </>
                ) : (
                  <>
                    <WifiOff className="h-2.5 w-2.5 text-[#FFB454]" aria-hidden="true" />
                    <span className="text-[#FFB454]">Offline</span>
                  </>
                )}
              </span>
            </div>
          </Link>

          {/* Compact Telugu-first Language Picker */}
          <div className="order-3 grid w-full grid-cols-4 gap-0.5 rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] p-0.5 sm:order-2 sm:flex sm:w-auto sm:items-center">
            {LOCALES.map((loc) => (
              <button
                key={loc}
                type="button"
                onClick={() => void switchLocale(loc)}
                aria-pressed={locale === loc}
                className={`min-h-[34px] min-w-0 truncate rounded-md px-1.5 text-[11px] font-medium transition-colors sm:px-2 ${
                  locale === loc
                    ? "bg-[#2DE2E6]/20 text-[#2DE2E6]"
                    : "text-[#A5BED0] hover:text-[#ECF6FA]"
                }`}
              >
                {loc === "te" ? "తెలుగు" : loc === "hi" ? "हिन्दी" : loc === "ta" ? "தமிழ்" : LOCALE_META[loc].nativeLabel}
              </button>
            ))}
          </div>

          <div className="order-2 flex shrink-0 items-center gap-1.5 sm:order-3">
            <button
              type="button"
              onClick={() => void toggleAccessibility("large_text")}
              aria-pressed={largeText}
              title={t("largeTextToggle")}
              aria-label={t("largeTextToggle")}
              className={`grid h-9 w-9 shrink-0 place-items-center rounded-lg border text-xs transition-colors ${
                largeText
                  ? "border-[#2DE2E6] bg-[#2DE2E6]/20 text-[#2DE2E6]"
                  : "border-[#8FD6E8]/25 bg-[#071A2C] text-[#A5BED0]"
              }`}
            >
              <Type className="h-4 w-4" aria-hidden="true" />
            </button>

            <button
              type="button"
              onClick={() => void toggleAccessibility("high_contrast")}
              aria-pressed={highContrast}
              title={t("highContrastToggle")}
              aria-label={t("highContrastToggle")}
              className={`grid h-9 w-9 shrink-0 place-items-center rounded-lg border text-xs transition-colors ${
                highContrast
                  ? "border-[#7BD389] bg-[#7BD389]/20 text-[#7BD389]"
                  : "border-[#8FD6E8]/25 bg-[#071A2C] text-[#A5BED0]"
              }`}
            >
              <Contrast className="h-4 w-4" aria-hidden="true" />
            </button>

            {user ? (
              <button
                type="button"
                onClick={() => void handleLogout()}
                aria-label="Sign out"
                title="Sign out"
                className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-[#8FD6E8]/25 bg-[#071A2C] text-[#A5BED0] hover:text-[#FFB454]"
              >
                <LogOut className="h-4 w-4" aria-hidden="true" />
              </button>
            ) : null}
          </div>
        </div>
      </header>

      {/* Top Offline / Pending Draft Sync Strip & Human Control Disclaimer */}
      <div className="mx-auto max-w-2xl space-y-2 px-3 pt-3 sm:px-5">
        {!isOnline || offlineSince ? (
          <div
            role="status"
            className="flex items-start gap-2.5 rounded-xl border border-[#FFB454]/50 bg-[#FFB454]/12 px-3.5 py-2.5 text-xs text-[#FFD89A]"
          >
            <WifiOff className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{t("offlineBanner", { time: offlineSince || "recent" })}</span>
          </div>
        ) : null}

        {isOnline && pendingDraftCount > 0 && onSyncPending ? (
          <button
            type="button"
            onClick={onSyncPending}
            className="flex min-h-[48px] w-full items-center justify-center gap-2 rounded-xl border border-[#2DE2E6]/50 bg-[#2DE2E6]/15 px-4 py-2.5 text-xs font-semibold text-[#2DE2E6]"
          >
            <Droplets className="h-4 w-4" aria-hidden="true" />
            <span>{t("pendingSyncBtn", { count: pendingDraftCount })}</span>
          </button>
        ) : null}

        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/90 px-3.5 py-2 text-[11px] text-[#B7CEDA]">
          <span>{t("controlNotice")}</span>
          <button
            type="button"
            onClick={() => window.dispatchEvent(new CustomEvent("qwater:open-farmer-assistant"))}
            title={t("voiceHelpPlaceholder")}
            className="inline-flex min-h-[32px] items-center gap-1.5 rounded-full border border-[#2DE2E6]/45 bg-[#2DE2E6]/10 px-2.5 py-1 text-[10px] font-medium text-[#2DE2E6] hover:bg-[#2DE2E6]/20"
          >
            <Mic className="h-3 w-3" aria-hidden="true" />
            <span>{t("voiceHelpPlaceholder")}</span>
          </button>
        </div>
      </div>

      {/* Main Content */}
      <main className="mx-auto max-w-2xl px-3 py-4 sm:px-5">{children}</main>
      <FarmerVoiceAssistant />

      {/* Desktop quick Map link + Sticky Bottom Mobile Navigation Bar */}
      <nav
        aria-label="Farmer mobile navigation"
        className="fixed bottom-0 left-0 right-0 z-40 border-t border-[#8FD6E8]/25 bg-[#04121F]/95 backdrop-blur-lg"
      >
        <div className="mx-auto grid max-w-2xl grid-cols-5">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`relative flex min-h-[56px] min-w-0 flex-col items-center justify-center gap-0.5 px-1 py-1.5 text-[11px] font-medium transition-colors ${
                  item.active ? "text-[#2DE2E6]" : "text-[#A5BED0] hover:text-[#ECF6FA]"
                }`}
              >
                <Icon className="h-5 w-5 shrink-0" aria-hidden="true" />
                <span className="max-w-full truncate">{item.label}</span>
                {item.badge && item.badge > 0 ? (
                  <span className="absolute right-2 top-1.5 grid h-4 min-w-[16px] place-items-center rounded-full bg-[#FFB454] px-1 font-mono-tech text-[9px] font-bold text-[#04121F]">
                    {item.badge}
                  </span>
                ) : null}
              </Link>
            );
          })}
          <Link
            href="/farmer/map"
            className={`flex min-h-[56px] min-w-0 flex-col items-center justify-center gap-0.5 px-1 py-1.5 text-[11px] font-medium transition-colors ${
              pathname.startsWith("/farmer/map")
                ? "text-[#2DE2E6]"
                : "text-[#A5BED0] hover:text-[#ECF6FA]"
            }`}
          >
            <MapIcon className="h-5 w-5 shrink-0" aria-hidden="true" />
            <span className="max-w-full truncate">{t("nav.map")}</span>
          </Link>
        </div>
      </nav>
    </div>
  );
}
