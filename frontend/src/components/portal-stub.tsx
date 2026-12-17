"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { ArrowLeft, ArrowUpRight, Clock, Layers, Sprout } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import { LanguageSwitcher } from "@/components/language-switcher";
import { CustomCursor } from "@/components/custom-cursor";

interface PortalStubProps {
  role: "admin" | "farmer";
}

export function PortalStub({ role }: PortalStubProps) {
  const t = useTranslations("stub");
  const navT = useTranslations("nav");
  const roadmap = t.raw(`${role}.roadmap`) as string[];
  const Icon = role === "admin" ? Layers : Sprout;

  return (
    <div className="relative min-h-screen overflow-hidden bg-[#04121F] text-[#ECF6FA]">
      <CustomCursor />

      {/* Subtle architectural water backdrop */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0"
        style={{
          background:
            role === "admin"
              ? "radial-gradient(circle at 78% 22%, rgba(45, 226, 230, 0.14), transparent 46%), radial-gradient(circle at 18% 82%, rgba(15, 163, 177, 0.12), transparent 44%)"
              : "radial-gradient(circle at 78% 22%, rgba(123, 211, 137, 0.14), transparent 46%), radial-gradient(circle at 18% 82%, rgba(45, 226, 230, 0.1), transparent 44%)",
        }}
      />
      <div className="noise-overlay pointer-events-none fixed inset-0" />

      <header className="relative z-10 border-b border-[#8FD6E8]/14 bg-[#04121F]/70 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-[84rem] items-center justify-between gap-4 px-5 sm:h-20 sm:px-8 lg:px-12">
          <Link href="/" data-cursor="magnetic" className="flex items-center gap-3">
            <span className="grid h-9 w-9 place-items-center rounded-md border border-[#2DE2E6]/45 bg-[#071A2C] font-display text-lg font-semibold text-[#2DE2E6]">
              Q
            </span>
            <span className="font-mono-tech text-xs font-semibold tracking-[0.18em] text-[#ECF6FA]">
              {navT("brand")}
            </span>
          </Link>
          <LanguageSwitcher compact />
        </div>
      </header>

      <main className="relative z-10 mx-auto flex min-h-[calc(100vh-5rem)] max-w-[84rem] items-center px-5 py-16 sm:px-8 lg:px-12">
        <div className="grid w-full gap-10 lg:grid-cols-12 lg:items-center">
          <div className="lg:col-span-7">
            <div className="flex flex-wrap items-center gap-3">
              <span className="inline-flex items-center gap-2 rounded-full border border-[#FFB454]/45 bg-[#FFB454]/12 px-3 py-1 font-mono-tech text-[11px] uppercase tracking-[0.18em] text-[#FFB454]">
                <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                {t("comingNext")}
              </span>
              <span className="font-mono-tech text-[11px] uppercase tracking-[0.2em] text-[#2DE2E6]">
                {t(`${role}.eyebrow`)}
              </span>
            </div>

            <h1 className="mt-6 font-display text-4xl font-normal leading-[1.06] tracking-[-0.025em] text-[#ECF6FA] sm:text-5xl lg:text-6xl">
              {t(`${role}.title`)}
            </h1>

            <p className="mt-5 max-w-xl text-base leading-relaxed text-[#A5BED0] sm:text-lg">
              {t(`${role}.description`)}
            </p>

            <div className="mt-9 flex flex-wrap items-center gap-4">
              <Button asChild variant="aqua" size="lg">
                <Link href="/">
                  <ArrowLeft className="h-4 w-4" />
                  <span>{t("backHome")}</span>
                </Link>
              </Button>
              {role === "admin" ? (
                <Button asChild variant="amber" size="lg">
                  <Link href="/admin/map">
                    <span>/admin/map</span>
                    <ArrowUpRight className="h-4 w-4" />
                  </Link>
                </Button>
              ) : null}
              <Button asChild variant="outline" size="lg">
                <Link href="/dashboard">
                  <span>{t("openPilot")}</span>
                  <ArrowUpRight className="h-4 w-4" />
                </Link>
              </Button>
            </div>
          </div>

          <div className="lg:col-span-5">
            <GlassPanel tone={role === "admin" ? "aqua" : "paddy"} ticks className="p-7 sm:p-8">
              <div className="flex items-center justify-between border-b border-[#8FD6E8]/14 pb-4">
                <span className="font-mono-tech text-[11px] uppercase tracking-[0.2em] text-[#9BB4C7]">
                  /{role}
                </span>
                <Icon
                  className={role === "admin" ? "h-5 w-5 text-[#2DE2E6]" : "h-5 w-5 text-[#7BD389]"}
                  aria-hidden="true"
                />
              </div>

              <ul className="mt-6 space-y-4">
                {roadmap.map((item, idx) => (
                  <li key={item} className="flex items-start gap-3.5 border-b border-[#8FD6E8]/10 pb-4 last:border-b-0 last:pb-0">
                    <span className="font-mono-tech text-xs text-[#2DE2E6]">
                      0{idx + 1}
                    </span>
                    <span className="text-sm leading-relaxed text-[#ECF6FA]">{item}</span>
                  </li>
                ))}
              </ul>
            </GlassPanel>
          </div>
        </div>
      </main>
    </div>
  );
}
