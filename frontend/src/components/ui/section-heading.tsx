import * as React from "react";
import { cn } from "@/lib/utils";

export interface SectionHeadingProps {
  index: string;
  title: string;
  accent?: string;
  description?: string;
  layout?: "stacked" | "split";
  accentTone?: "aqua" | "paddy" | "amber";
  className?: string;
}

const accentColorMap = {
  aqua: "text-[#2DE2E6]",
  paddy: "text-[#7BD389]",
  amber: "text-[#FFB454]",
} as const;

export function SectionHeading({
  index,
  title,
  accent,
  description,
  layout = "stacked",
  accentTone = "aqua",
  className,
}: SectionHeadingProps) {
  return (
    <div
      className={cn(
        layout === "split"
          ? "grid gap-6 lg:grid-cols-12 lg:items-end"
          : "space-y-4",
        className
      )}
    >
      <div className={cn(layout === "split" ? "lg:col-span-7" : "")}>
        <div className="mb-4 flex items-center gap-3">
          <span className="font-mono-tech text-[11px] uppercase tracking-[0.22em] text-[#2DE2E6]">
            {index}
          </span>
          <span
            aria-hidden="true"
            className="h-px flex-1 max-w-[140px] bg-gradient-to-r from-[#2DE2E6]/60 to-transparent"
          />
        </div>
        <h2 className="font-display text-3xl font-normal leading-[1.06] tracking-[-0.025em] text-[#ECF6FA] sm:text-4xl lg:text-5xl">
          <span>{title}</span>
          {accent ? (
            <>
              {" "}
              <em className={cn("italic font-normal", accentColorMap[accentTone])}>
                {accent}
              </em>
            </>
          ) : null}
        </h2>
      </div>

      {description ? (
        <p
          className={cn(
            "text-sm leading-relaxed text-[#A5BED0] sm:text-base",
            layout === "split" ? "lg:col-span-5 lg:pb-1" : "max-w-2xl"
          )}
        >
          {description}
        </p>
      ) : null}
    </div>
  );
}
