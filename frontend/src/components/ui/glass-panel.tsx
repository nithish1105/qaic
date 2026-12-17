import * as React from "react";
import { cn } from "@/lib/utils";

type GlassTone = "default" | "aqua" | "teal" | "paddy" | "amber";

const toneClasses: Record<GlassTone, string> = {
  default: "border-[#8FD6E8]/15 bg-[#071A2C]/65",
  aqua: "border-[#2DE2E6]/28 bg-[#071E30]/72 shadow-[0_0_40px_rgba(45,226,230,0.08)]",
  teal: "border-[#0FA3B1]/30 bg-[#061D2B]/72",
  paddy: "border-[#7BD389]/25 bg-[#061D25]/70",
  amber: "border-[#FFB454]/30 bg-[#101C28]/74 shadow-[0_0_36px_rgba(255,180,84,0.08)]",
};

export interface GlassPanelProps extends React.HTMLAttributes<HTMLDivElement> {
  tone?: GlassTone;
  ticks?: boolean;
}

export const GlassPanel = React.forwardRef<HTMLDivElement, GlassPanelProps>(
  ({ className, tone = "default", ticks = false, children, ...props }, ref) => {
    return (
      <div
        ref={ref}
        className={cn(
          "relative rounded-lg border backdrop-blur-md transition-colors duration-300",
          "shadow-[0_24px_64px_rgba(2,10,18,0.48),inset_0_1px_0_rgba(143,214,232,0.12)]",
          toneClasses[tone],
          className
        )}
        {...props}
      >
        {ticks ? (
          <>
            <span
              aria-hidden="true"
              className="pointer-events-none absolute -top-px -left-px h-2.5 w-2.5 border-t border-l border-[#2DE2E6]/60"
            />
            <span
              aria-hidden="true"
              className="pointer-events-none absolute -top-px -right-px h-2.5 w-2.5 border-t border-r border-[#2DE2E6]/60"
            />
            <span
              aria-hidden="true"
              className="pointer-events-none absolute -bottom-px -left-px h-2.5 w-2.5 border-b border-l border-[#2DE2E6]/60"
            />
            <span
              aria-hidden="true"
              className="pointer-events-none absolute -bottom-px -right-px h-2.5 w-2.5 border-b border-r border-[#2DE2E6]/60"
            />
          </>
        ) : null}
        {children}
      </div>
    );
  }
);

GlassPanel.displayName = "GlassPanel";
