"use client";

import * as React from "react";
import { useLocale, useTranslations } from "next-intl";
import { AlertTriangle, Clock, ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function useLocaleFormatters() {
  const locale = useLocale();
  const numFmt = React.useMemo(
    () => new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }),
    [locale]
  );
  const intFmt = React.useMemo(
    () => new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }),
    [locale]
  );
  const dateFmt = React.useMemo(
    () =>
      new Intl.DateTimeFormat(locale, {
        dateStyle: "medium",
        timeStyle: "short",
      }),
    [locale]
  );
  return { locale, numFmt, intFmt, dateFmt };
}

export function ProvenanceBadge({
  isDemo,
  quality,
  source,
  observedAt,
  className,
}: {
  isDemo?: boolean;
  quality?: string | null;
  source?: string | null;
  observedAt?: string | null;
  className?: string;
}) {
  const t = useTranslations("adminPortal");
  const { dateFmt } = useLocaleFormatters();

  const qualityLabel = React.useMemo(() => {
    if (quality === "manually_entered") return t("provenance.manual");
    if (quality === "measured") return t("provenance.measured");
    if (quality === "digitized_unverified") return t("provenance.unverified");
    if (quality === "estimated") return t("provenance.estimated");
    if (quality === "demo_synthetic") return t("provenance.estimated");
    if (isDemo) return t("provenance.demo");
    return quality || t("provenance.estimated");
  }, [isDemo, quality, t]);

  const badgeTone =
    quality === "measured" && !isDemo
      ? "border-[#7BD389]/45 bg-[#7BD389]/10 text-[#7BD389]"
      : quality === "manually_entered"
      ? "border-[#2DE2E6]/45 bg-[#2DE2E6]/10 text-[#2DE2E6]"
      : "border-[#FFB454]/45 bg-[#FFB454]/10 text-[#FFB454]";

  const showDemoPrefix = Boolean(isDemo && quality !== "manually_entered" && qualityLabel !== t("provenance.demo"));

  return (
    <div className={cn("inline-flex flex-wrap items-center gap-2", className)}>
      <span
        className={cn(
          "inline-flex items-center rounded-full border px-2 py-0.5 font-mono-tech text-[10px] uppercase tracking-wider",
          badgeTone
        )}
      >
        {showDemoPrefix ? `${t("provenance.demo")} · ` : ""}
        {qualityLabel}
      </span>
      {source ? (
        <span className="font-mono-tech text-[10px] text-[#9BB4C7]" title={source}>
          {source}
        </span>
      ) : null}
      {observedAt ? (
        <span className="inline-flex items-center gap-1 font-mono-tech text-[10px] text-[#9BB4C7]">
          <Clock className="h-3 w-3" aria-hidden="true" />
          {dateFmt.format(new Date(observedAt))}
        </span>
      ) : null}
    </div>
  );
}

export function AdminLoadingSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-3 animate-pulse" aria-busy="true" aria-label="Loading portal workspace">
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="h-16 rounded-xl border border-[#8FD6E8]/15 bg-[#071A2C]/65"
        />
      ))}
    </div>
  );
}

export function AdminEmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="q-panel rounded-xl border border-dashed border-[#8FD6E8]/25 bg-[#071A2C]/55 p-8 text-center">
      <p className="font-display text-base font-medium text-[#ECF6FA]">{title}</p>
      <p className="mx-auto mt-1.5 max-w-md text-xs text-[#9BB4C7]">{description}</p>
      {action ? <div className="mt-4 flex justify-center">{action}</div> : null}
    </div>
  );
}

export function AdminErrorState({
  error,
  onRetry,
}: {
  error: string;
  onRetry?: () => void;
}) {
  const t = useTranslations("adminPortal");
  return (
    <div
      role="alert"
      className="q-panel rounded-xl border border-red-400/40 bg-red-950/25 p-5 text-sm text-red-100"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-start gap-3">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-[#FFB454]" aria-hidden="true" />
          <div>
            <p className="font-semibold">{t("states.errorTitle")}</p>
            <p className="mt-0.5 text-xs text-red-200/90">{error}</p>
          </div>
        </div>
        {onRetry ? (
          <Button type="button" size="sm" variant="outline" onClick={onRetry}>
            {t("actions.retry")}
          </Button>
        ) : null}
      </div>
    </div>
  );
}

export function AdminPermissionDenied({
  role,
  section,
}: {
  role: string;
  section: string;
}) {
  const t = useTranslations("adminPortal");
  return (
    <div
      role="alert"
      className="q-panel mx-auto mt-10 max-w-xl rounded-2xl border border-[#FFB454]/40 bg-[#071A2C]/85 p-8 text-center shadow-lg"
    >
      <ShieldAlert className="mx-auto h-10 w-10 text-[#FFB454]" aria-hidden="true" />
      <h2 className="mt-4 font-display text-xl font-semibold text-[#ECF6FA]">
        {t("states.accessDeniedTitle")}
      </h2>
      <p className="mt-2 text-sm text-[#9BB4C7]">
        {t("states.accessDeniedBody", { role, section })}
      </p>
      <p className="mt-3 font-mono-tech text-[11px] uppercase tracking-wider text-[#FFB454]">
        {t("states.serverEnforcedNotice")}
      </p>
    </div>
  );
}
