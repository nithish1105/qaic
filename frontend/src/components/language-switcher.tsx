"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Globe } from "lucide-react";
import { LOCALE_META, LOCALES, type Locale } from "@/i18n/config";
import { cn } from "@/lib/utils";

export interface LanguageSwitcherProps {
  compact?: boolean;
  className?: string;
}

export function LanguageSwitcher({ compact = false, className }: LanguageSwitcherProps) {
  const activeLocale = useLocale() as Locale;
  const t = useTranslations("languageSwitcher");
  const router = useRouter();
  const [pendingLocale, setPendingLocale] = React.useState<Locale | null>(null);
  const [isPending, startTransition] = React.useTransition();

  async function selectLocale(nextLocale: Locale) {
    if (nextLocale === activeLocale || isPending) return;
    setPendingLocale(nextLocale);
    try {
      const response = await fetch("/api/locale", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ locale: nextLocale }),
      });
      if (response.ok) {
        startTransition(() => {
          router.refresh();
        });
      }
    } finally {
      setPendingLocale(null);
    }
  }

  return (
    <div
      role="group"
      aria-label={t("label")}
      className={cn(
        "inline-flex items-center gap-1 rounded-full border border-[#8FD6E8]/20 bg-[#071A2C]/80 p-1 backdrop-blur-md",
        className
      )}
    >
      {!compact ? (
        <span className="pl-2 pr-1 text-[#7696AF]" aria-hidden="true">
          <Globe className="h-3.5 w-3.5" />
        </span>
      ) : null}
      {LOCALES.map((loc) => {
        const meta = LOCALE_META[loc];
        const isActive = (pendingLocale ?? activeLocale) === loc;
        return (
          <button
            key={loc}
            type="button"
            data-cursor="magnetic"
            aria-pressed={isActive}
            disabled={isPending && pendingLocale === loc}
            onClick={() => selectLocale(loc)}
            className={cn(
              "rounded-full px-2.5 py-1 text-[11px] font-medium tracking-wide transition-all duration-200",
              isActive
                ? "bg-[#2DE2E6]/18 text-[#2DE2E6] shadow-[inset_0_0_0_1px_rgba(45,226,230,0.45)]"
                : "text-[#A5BED0] hover:text-[#ECF6FA] hover:bg-white/5"
            )}
          >
            {meta.nativeLabel}
          </button>
        );
      })}
    </div>
  );
}
