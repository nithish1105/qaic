"use client";

import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "relative inline-flex items-center justify-center gap-2.5 whitespace-nowrap rounded-md text-sm font-medium tracking-tight transition-[color,background-color,border-color,box-shadow,transform] duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2DE2E6] focus-visible:ring-offset-2 focus-visible:ring-offset-[#04121F] disabled:pointer-events-none disabled:opacity-45 select-none",
  {
    variants: {
      variant: {
        amber:
          "bg-[#FFB454] text-[#04121F] font-semibold border border-[#FFD18C]/60 shadow-[0_0_28px_rgba(255,180,84,0.24)] hover:bg-[#FFC270] hover:shadow-[0_0_38px_rgba(255,180,84,0.38)] active:scale-[0.98]",
        aqua:
          "bg-[#0B243B]/75 text-[#ECF6FA] border border-[#2DE2E6]/45 backdrop-blur-md shadow-[0_0_24px_rgba(45,226,230,0.12)] hover:border-[#2DE2E6] hover:bg-[#0FA3B1]/20 hover:shadow-[0_0_34px_rgba(45,226,230,0.28)] active:scale-[0.98]",
        outline:
          "bg-transparent text-[#ECF6FA] border border-[#8FD6E8]/25 hover:border-[#2DE2E6]/60 hover:bg-[#0B243B]/60 active:scale-[0.98]",
        ghost:
          "bg-transparent text-[#A5BED0] hover:text-[#ECF6FA] hover:bg-[#0B243B]/50 active:scale-[0.98]",
      },
      size: {
        sm: "h-9 px-3.5 text-xs",
        md: "h-11 px-5 text-sm",
        lg: "h-12 px-7 text-sm sm:text-base",
      },
    },
    defaultVariants: {
      variant: "aqua",
      size: "md",
    },
  }
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
  magnetic?: boolean;
  magneticStrength?: number;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  (
    {
      className,
      variant,
      size,
      asChild = false,
      magnetic = true,
      magneticStrength = 0.28,
      onPointerMove,
      onPointerLeave,
      style,
      ...props
    },
    ref
  ) => {
    const internalRef = React.useRef<HTMLButtonElement | null>(null);
    const [offset, setOffset] = React.useState({ x: 0, y: 0 });
    const [magneticEnabled, setMagneticEnabled] = React.useState(false);

    React.useEffect(() => {
      if (!magnetic || typeof window === "undefined") return;
      const finePointer = window.matchMedia("(pointer: fine)").matches;
      const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      setMagneticEnabled(finePointer && !reducedMotion);
    }, [magnetic]);

    const mergedRef = React.useCallback(
      (node: HTMLButtonElement | null) => {
        internalRef.current = node;
        if (typeof ref === "function") ref(node);
        else if (ref) ref.current = node;
      },
      [ref]
    );

    const handlePointerMove = (e: React.PointerEvent<HTMLButtonElement>) => {
      if (magneticEnabled && internalRef.current) {
        const rect = internalRef.current.getBoundingClientRect();
        const relX = e.clientX - (rect.left + rect.width / 2);
        const relY = e.clientY - (rect.top + rect.height / 2);
        setOffset({
          x: Math.max(-14, Math.min(14, relX * magneticStrength)),
          y: Math.max(-10, Math.min(10, relY * magneticStrength)),
        });
      }
      onPointerMove?.(e);
    };

    const handlePointerLeave = (e: React.PointerEvent<HTMLButtonElement>) => {
      if (magneticEnabled) {
        setOffset({ x: 0, y: 0 });
      }
      onPointerLeave?.(e);
    };

    const Comp = asChild ? Slot : "button";

    return (
      <Comp
        ref={mergedRef}
        data-cursor="magnetic"
        className={cn(buttonVariants({ variant, size }), className)}
        onPointerMove={handlePointerMove}
        onPointerLeave={handlePointerLeave}
        style={{
          ...style,
          transform:
            magneticEnabled && (offset.x !== 0 || offset.y !== 0)
              ? `translate3d(${offset.x.toFixed(2)}px, ${offset.y.toFixed(2)}px, 0)`
              : style?.transform,
        }}
        {...props}
      />
    );
  }
);

Button.displayName = "Button";

export { buttonVariants };
