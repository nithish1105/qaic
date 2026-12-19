"use client";

import * as React from "react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { Menu, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LanguageSwitcher } from "@/components/language-switcher";
import { cn } from "@/lib/utils";

export function SiteHeader() {
  const t = useTranslations("nav");
  const [scrolled, setScrolled] = React.useState(false);
  const [menuOpen, setMenuOpen] = React.useState(false);

  React.useEffect(() => {
    const onScroll = () => {
      setScrolled(window.scrollY > 36);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const navItems = [
    { href: "#problem", label: t("story"), isRoute: false },
    { href: "#intelligence", label: t("pipeline"), isRoute: false },
    { href: "#challenges", label: t("challenges"), isRoute: false },
    { href: "#portals", label: t("portals"), isRoute: false },
    { href: "/map", label: t("map"), isRoute: true },
  ];

  return (
    <header
      className={cn(
        "fixed inset-x-0 top-0 z-50 transition-all duration-300",
        scrolled
          ? "border-b border-[#8FD6E8]/15 bg-[#04121F]/80 backdrop-blur-lg"
          : "border-b border-transparent bg-gradient-to-b from-[#04121F]/75 to-transparent"
      )}
    >
      <div className="mx-auto flex h-16 max-w-[84rem] items-center justify-between gap-4 px-5 sm:h-20 sm:px-8 lg:px-12">
        <Link
          href="/"
          data-cursor="magnetic"
          className="group flex items-center gap-3 focus-visible:rounded-md"
        >
          <span className="relative grid h-9 w-9 place-items-center rounded-md border border-[#2DE2E6]/45 bg-[#071A2C]/90 font-display text-lg font-semibold text-[#2DE2E6] shadow-[0_0_20px_rgba(45,226,230,0.18)] transition-colors group-hover:border-[#2DE2E6]">
            Q
          </span>
          <span className="flex flex-col">
            <span className="font-mono-tech text-xs font-semibold tracking-[0.18em] text-[#ECF6FA]">
              {t("brand")}
            </span>
            <span className="hidden text-[10px] tracking-[0.12em] text-[#7696AF] sm:block">
              {t("subtitle")}
            </span>
          </span>
        </Link>

        <nav
          aria-label={t("subtitle")}
          className="hidden items-center gap-7 lg:flex"
        >
          {navItems.map((item) =>
            item.isRoute ? (
              <Link
                key={item.href}
                href={item.href}
                data-cursor="magnetic"
                className="text-xs font-medium tracking-wide text-[#2DE2E6] transition-colors hover:text-[#7FF3F6]"
              >
                {item.label}
              </Link>
            ) : (
              <a
                key={item.href}
                href={item.href}
                data-cursor="magnetic"
                className="text-xs font-medium tracking-wide text-[#A5BED0] transition-colors hover:text-[#2DE2E6]"
              >
                {item.label}
              </a>
            )
          )}
        </nav>

        <div className="hidden items-center gap-3 md:flex">
          <LanguageSwitcher compact />
          <Button asChild variant="aqua" size="sm">
            <Link href="/admin" prefetch={false}>{t("adminLogin")}</Link>
          </Button>
        </div>

        <button
          type="button"
          className="inline-flex h-10 w-10 items-center justify-center rounded-md border border-[#8FD6E8]/20 bg-[#071A2C]/80 text-[#ECF6FA] md:hidden"
          aria-expanded={menuOpen}
          aria-controls="mobile-nav-drawer"
          aria-label={menuOpen ? t("closeMenu") : t("openMenu")}
          onClick={() => setMenuOpen((prev) => !prev)}
        >
          {menuOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
        </button>
      </div>

      {/* Mobile Navigation Drawer */}
      {menuOpen ? (
        <div
          id="mobile-nav-drawer"
          className="border-t border-[#8FD6E8]/15 bg-[#04121F]/95 px-5 py-5 backdrop-blur-xl md:hidden"
        >
          <nav aria-label="Mobile navigation" className="flex flex-col gap-3">
            {navItems.map((item) =>
              item.isRoute ? (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setMenuOpen(false)}
                  className="border-b border-[#8FD6E8]/10 py-2.5 text-sm text-[#2DE2E6]"
                >
                  {item.label}
                </Link>
              ) : (
                <a
                  key={item.href}
                  href={item.href}
                  onClick={() => setMenuOpen(false)}
                  className="border-b border-[#8FD6E8]/10 py-2.5 text-sm text-[#ECF6FA]"
                >
                  {item.label}
                </a>
              )
            )}
          </nav>
          <div className="mt-5 flex flex-wrap items-center justify-between gap-4">
            <LanguageSwitcher />
            <Button asChild variant="amber" size="sm">
              <Link href="/admin" prefetch={false} onClick={() => setMenuOpen(false)}>
                {t("adminLogin")}
              </Link>
            </Button>
          </div>
        </div>
      ) : null}
    </header>
  );
}
