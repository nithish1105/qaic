"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import { ArrowRight, Scale } from "lucide-react";
import { GlassPanel } from "@/components/ui/glass-panel";
import type {
  LegalConstraintItem,
  ReservoirDetailItem,
  TransferLinkItem,
} from "@/lib/api";

interface InterBasinLinkPanelProps {
  transferLinks: TransferLinkItem[];
  reservoirs: ReservoirDetailItem[];
  constraints: LegalConstraintItem[];
}

export function InterBasinLinkPanel({
  transferLinks,
  reservoirs,
  constraints,
}: InterBasinLinkPanelProps) {
  const t = useTranslations("networkUi");
  const portalT = useTranslations("portal");

  const resMap = React.useMemo(
    () => new Map(reservoirs.map((r) => [r.id, r])),
    [reservoirs]
  );

  return (
    <div className="space-y-6">
      <div className="rounded-md border border-[#8FD6E8]/20 bg-[#071A2C]/65 px-4 py-2.5 text-xs text-[#A5BED0]">
        {t("readOnlyNotice")}
      </div>

      {transferLinks.length === 0 ? (
        <GlassPanel className="p-6 text-sm text-[#9BB4C7]">
          No inter-basin transfer links registered in this view.
        </GlassPanel>
      ) : (
        transferLinks.map((link) => {
          const fromRes = resMap.get(link.from_reservoir_id);
          const toRes = link.to_reservoir_id
            ? resMap.get(link.to_reservoir_id)
            : undefined;
          const matchingConstraints = constraints.filter(
            (c) => c.applies_to_id === link.id || c.constraint_type === "tribunal_award"
          );
          const capM3s =
            link.max_transfer_m3s ?? (link.max_transfer_mcm_day * 1e6) / 86400;

          return (
            <GlassPanel key={link.id} className="space-y-6 p-6">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-mono-tech text-[11px] uppercase tracking-wider text-[#FFB454]">
                    {link.code}
                  </span>
                  <h3 className="mt-1 font-display text-2xl text-[#ECF6FA]">
                    {link.name_en}
                  </h3>
                </div>
                {link.is_demo ? (
                  <span className="rounded-full border border-[#FFB454]/45 bg-[#FFB454]/10 px-2.5 py-0.5 font-mono-tech text-[10px] text-[#FFB454]">
                    {portalT("demoBadge")}
                  </span>
                ) : null}
              </div>

              <div className="grid items-center gap-4 lg:grid-cols-11">
                <div className="rounded-lg border border-[#2DE2E6]/35 bg-[#04121F]/80 p-4 lg:col-span-4">
                  <p className="font-mono-tech text-[10px] uppercase tracking-wider text-[#2DE2E6]">
                    Donor Basin (Godavari Side)
                  </p>
                  <p className="mt-1 text-base font-medium text-[#ECF6FA]">
                    {fromRes?.name_en || link.from_reservoir_id}
                  </p>
                  <p className="mt-1 font-mono-tech text-xs text-[#9BB4C7]">
                    Live: {fromRes?.live_capacity_mcm ?? "-"} MCM
                  </p>
                </div>

                <div className="flex flex-col items-center justify-center rounded-lg border border-[#FFB454]/35 bg-[#04121F]/70 p-4 text-center lg:col-span-3">
                  <ArrowRight className="h-5 w-5 text-[#FFB454]" aria-hidden="true" />
                  <p className="mt-1 font-mono-tech text-sm font-semibold text-[#ECF6FA]">
                    {capM3s.toFixed(1)} m³/s
                  </p>
                  <p className="font-mono-tech text-[11px] text-[#A5BED0]">
                    {link.max_transfer_mcm_day.toFixed(2)} MCM/day · Loss {(link.loss_fraction * 100).toFixed(1)}%
                  </p>
                </div>

                <div className="rounded-lg border border-[#7BD389]/35 bg-[#04121F]/80 p-4 lg:col-span-4">
                  <p className="font-mono-tech text-[10px] uppercase tracking-wider text-[#7BD389]">
                    Recipient Basin (Krishna Side)
                  </p>
                  <p className="mt-1 text-base font-medium text-[#ECF6FA]">
                    {toRes?.name_en || "Krishna Main Canal System"}
                  </p>
                  <p className="mt-1 font-mono-tech text-xs text-[#9BB4C7]">
                    Live: {toRes?.live_capacity_mcm ?? "-"} MCM
                  </p>
                </div>
              </div>

              {matchingConstraints.length > 0 ? (
                <div className="space-y-2 border-t border-[#8FD6E8]/15 pt-4">
                  <p className="flex items-center gap-1.5 font-mono-tech text-[11px] uppercase tracking-wider text-[#FFB454]">
                    <Scale className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Active Legal & Tribunal Ceilings</span>
                  </p>
                  <div className="grid gap-3 md:grid-cols-2">
                    {matchingConstraints.map((c) => (
                      <div
                        key={c.id}
                        className="rounded-md border border-[#8FD6E8]/18 bg-[#04121F]/65 p-3 text-xs"
                      >
                        <p className="font-medium text-[#ECF6FA]">{c.title}</p>
                        <p className="mt-1 font-mono-tech text-[#FFB454]">
                          {c.original_limit_value} {c.original_unit} ({c.limit_value_si.toExponential(3)} SI) · {c.period}
                        </p>
                        <p className="mt-1 text-[11px] text-[#9BB4C7]">
                          Ref: {c.source_document}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </GlassPanel>
          );
        })
      )}
    </div>
  );
}
