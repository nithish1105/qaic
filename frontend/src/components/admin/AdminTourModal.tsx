"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import { CheckCircle2, Compass, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useAdminPortal } from "./AdminPortalContext";

export function AdminTourModal() {
  const { user, tourOpen, setTourOpen } = useAdminPortal();
  const t = useTranslations("adminPortal");
  const [step, setStep] = React.useState(0);

  const roleKey = user?.role || "analyst";

  const steps = React.useMemo(() => {
    const base = [
      {
        title: t("tour.welcomeTitle"),
        body: t("tour.welcomeBody"),
      },
      {
        title: t(`tour.roles.${roleKey}.step1Title`),
        body: t(`tour.roles.${roleKey}.step1Body`),
      },
      {
        title: t(`tour.roles.${roleKey}.step2Title`),
        body: t(`tour.roles.${roleKey}.step2Body`),
      },
    ];
    return base;
  }, [roleKey, t]);

  if (!tourOpen || !user) return null;

  function finish() {
    if (user) {
      try {
        window.localStorage.setItem(`qwater_tour_done_${user.role}_${user.id}`, "1");
      } catch {
        // Ignore storage errors
      }
    }
    setStep(0);
    setTourOpen(false);
  }

  const current = steps[step] || steps[0];

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#020A12]/80 px-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label={t("tour.dialogLabel")}
    >
      <div className="q-panel w-full max-w-lg rounded-2xl border border-[#2DE2E6]/35 bg-[#071A2C] p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5 text-[#2DE2E6]">
            <Compass className="h-5 w-5" aria-hidden="true" />
            <span className="font-mono-tech text-[11px] uppercase tracking-wider">
              {t("tour.badge", { role: user.role })}
            </span>
          </div>
          <button
            type="button"
            onClick={finish}
            aria-label={t("actions.close")}
            className="rounded-md p-1 text-[#9BB4C7] hover:text-[#ECF6FA]"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <h2 className="mt-3 font-display text-xl font-semibold text-[#ECF6FA]">{current.title}</h2>
        <p className="mt-2 text-sm leading-relaxed text-[#9BB4C7]">{current.body}</p>

        <div className="mt-4 flex items-center gap-1.5">
          {steps.map((_, idx) => (
            <span
              key={idx}
              className={`h-1.5 flex-1 rounded-full ${
                idx <= step ? "bg-[#2DE2E6]" : "bg-[#8FD6E8]/20"
              }`}
            />
          ))}
        </div>

        <div className="mt-6 flex items-center justify-between gap-3">
          <Button type="button" variant="outline" size="sm" onClick={finish}>
            {t("tour.skip")}
          </Button>
          <div className="flex items-center gap-2">
            {step > 0 ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setStep((s) => Math.max(0, s - 1))}
              >
                {t("actions.back")}
              </Button>
            ) : null}
            {step < steps.length - 1 ? (
              <Button type="button" size="sm" onClick={() => setStep((s) => s + 1)}>
                {t("actions.next")}
              </Button>
            ) : (
              <Button type="button" size="sm" onClick={finish}>
                <CheckCircle2 className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                {t("tour.finish")}
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
