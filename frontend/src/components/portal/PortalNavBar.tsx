"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { Cpu, Droplets, GitBranch, LogOut, Map as MapIcon, ShieldCheck, UserCircle2 } from "lucide-react";
import { CustomCursor } from "@/components/custom-cursor";
import { useInsideAdminShell } from "@/components/admin/AdminPortalContext";
import { LanguageSwitcher } from "@/components/language-switcher";
import { Button } from "@/components/ui/button";
import { apiClient, type AuthUserSummary } from "@/lib/api";

interface PortalNavBarProps {
  user: AuthUserSummary | null;
  portalKind: "admin" | "farmer" | "profile";
}

export function PortalNavBar({ user, portalKind }: PortalNavBarProps) {
  const t = useTranslations("portal");
  const navT = useTranslations("nav");
  const netT = useTranslations("networkUi");
  const demT = useTranslations("demandUi");
  const optT = useTranslations("optimizerUi");
  const router = useRouter();
  const pathname = usePathname();
  const insideAdminShell = useInsideAdminShell();
  const [signingOut, setSigningOut] = React.useState(false);

  if (insideAdminShell && portalKind === "admin") {
    return null;
  }

  const isFarmer = user?.role === "farmer";
  const overviewHref = isFarmer ? "/farmer" : "/admin";
  const mapHref = isFarmer ? "/farmer/map" : "/admin/map";

  async function handleSignOut() {
    setSigningOut(true);
    try {
      await apiClient.logout();
    } catch {
      // Proceed to login even if the session has already expired or backend is offline
    } finally {
      setSigningOut(false);
      router.replace("/login");
    }
  }

  return (
    <>
      <CustomCursor />
      <header className="sticky top-0 z-40 border-b border-[#8FD6E8]/15 bg-[#04121F]/85 backdrop-blur-lg">
        <div className="mx-auto flex h-16 max-w-[84rem] items-center justify-between gap-4 px-5 sm:px-8 lg:px-12">
          <div className="flex items-center gap-4 sm:gap-6">
            <Link href="/" className="flex items-center gap-3">
              <span className="grid h-9 w-9 place-items-center rounded-md border border-[#2DE2E6]/45 bg-[#071A2C] font-display text-lg font-semibold text-[#2DE2E6]">
                Q
              </span>
              <span className="hidden font-mono-tech text-xs font-semibold tracking-[0.18em] text-[#ECF6FA] sm:inline">
                {navT("brand")}
              </span>
            </Link>

            {user ? (
              <nav className="hidden items-center gap-2 md:flex" aria-label="Portal navigation">
                <Link
                  href={overviewHref}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs transition-colors ${
                    portalKind !== "profile" &&
                    pathname !== "/admin/network" &&
                    pathname !== "/admin/demand" &&
                    pathname !== "/admin/optimizer"
                      ? "bg-[#2DE2E6]/15 text-[#2DE2E6]"
                      : "text-[#A5BED0] hover:text-[#ECF6FA]"
                  }`}
                >
                  <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t("overviewLink")}</span>
                </Link>
                {!isFarmer ? (
                  <>
                    <Link
                      href="/admin/network"
                      className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs transition-colors ${
                        pathname === "/admin/network"
                          ? "bg-[#2DE2E6]/15 text-[#2DE2E6]"
                          : "text-[#A5BED0] hover:text-[#ECF6FA]"
                      }`}
                    >
                      <GitBranch className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{netT("navLink")}</span>
                    </Link>
                    <Link
                      href="/admin/demand"
                      className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs transition-colors ${
                        pathname === "/admin/demand"
                          ? "bg-[#2DE2E6]/15 text-[#2DE2E6]"
                          : "text-[#A5BED0] hover:text-[#ECF6FA]"
                      }`}
                    >
                      <Droplets className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{demT("navLink")}</span>
                    </Link>
                    <Link
                      href="/admin/optimizer"
                      className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs transition-colors ${
                        pathname === "/admin/optimizer"
                          ? "bg-[#2DE2E6]/15 text-[#2DE2E6]"
                          : "text-[#A5BED0] hover:text-[#ECF6FA]"
                      }`}
                    >
                      <Cpu className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{optT("navLink")}</span>
                    </Link>
                  </>
                ) : null}
                <Link
                  href={mapHref}
                  className="inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs text-[#A5BED0] transition-colors hover:text-[#2DE2E6]"
                >
                  <MapIcon className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t("mapLink")}</span>
                </Link>
                <Link
                  href="/profile"
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs transition-colors ${
                    portalKind === "profile"
                      ? "bg-[#2DE2E6]/15 text-[#2DE2E6]"
                      : "text-[#A5BED0] hover:text-[#ECF6FA]"
                  }`}
                >
                  <UserCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t("profileLink")}</span>
                </Link>
              </nav>
            ) : null}
          </div>

          <div className="flex items-center gap-2.5 sm:gap-3">
            {user?.is_demo ? (
              <span className="hidden rounded-full border border-[#FFB454]/45 bg-[#FFB454]/10 px-2.5 py-0.5 font-mono-tech text-[10px] uppercase tracking-wider text-[#FFB454] sm:inline-flex">
                {t("demoBadge")}
              </span>
            ) : null}
            <LanguageSwitcher compact />
            {user ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={handleSignOut}
                disabled={signingOut}
                className="border-[#8FD6E8]/25 bg-[#071A2C]/80 text-xs text-[#ECF6FA] hover:border-[#FFB454]/60 hover:text-[#FFB454]"
              >
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">{t("signOut")}</span>
              </Button>
            ) : null}
          </div>
        </div>
      </header>
    </>
  );
}
