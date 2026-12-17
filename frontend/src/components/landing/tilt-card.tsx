"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

export interface TiltCardProps extends React.HTMLAttributes<HTMLDivElement> {
  maxTilt?: number;
  glowColor?: string;
}

export function TiltCard({
  className,
  maxTilt = 7,
  glowColor = "rgba(45, 226, 230, 0.16)",
  children,
  style,
  ...props
}: TiltCardProps) {
  const cardRef = React.useRef<HTMLDivElement | null>(null);
  const [tiltEnabled, setTiltEnabled] = React.useState(false);
  const [transform, setTransform] = React.useState("");
  const [spot, setSpot] = React.useState({ x: 50, y: 50, active: false });

  React.useEffect(() => {
    if (typeof window === "undefined") return;
    const fine = window.matchMedia("(pointer: fine)").matches;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    setTiltEnabled(fine && !reduced);
  }, []);

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!tiltEnabled || !cardRef.current) return;
    const rect = cardRef.current.getBoundingClientRect();
    const px = (e.clientX - rect.left) / rect.width;
    const py = (e.clientY - rect.top) / rect.height;
    const rotateY = (px - 0.5) * maxTilt * 2;
    const rotateX = (0.5 - py) * maxTilt * 2;

    setTransform(
      `perspective(950px) rotateX(${rotateX.toFixed(2)}deg) rotateY(${rotateY.toFixed(2)}deg) translateZ(6px)`
    );
    setSpot({ x: px * 100, y: py * 100, active: true });
  };

  const handlePointerLeave = () => {
    setTransform("");
    setSpot((s) => ({ ...s, active: false }));
  };

  return (
    <div
      ref={cardRef}
      onPointerMove={handlePointerMove}
      onPointerLeave={handlePointerLeave}
      className={cn(
        "relative transition-transform duration-300 ease-out will-change-transform",
        className
      )}
      style={{
        ...style,
        transform: transform || style?.transform,
      }}
      {...props}
    >
      {/* Subtle pointer-tracked specular sheen */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 rounded-[inherit] transition-opacity duration-300"
        style={{
          opacity: spot.active && tiltEnabled ? 1 : 0,
          background: `radial-gradient(420px circle at ${spot.x}% ${spot.y}%, ${glowColor}, transparent 65%)`,
        }}
      />
      {children}
    </div>
  );
}
