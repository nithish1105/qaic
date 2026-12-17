"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import { getDeviceCapabilities, type RenderTier } from "@/lib/device-capabilities";
import type { ScrollSceneState } from "./scene-state";

const WaterCanvas = dynamic(() => import("./water-canvas"), {
  ssr: false,
});

interface SceneBackdropProps {
  sceneStateRef: React.MutableRefObject<ScrollSceneState>;
  onReady: () => void;
}

function StaticHydroFallback() {
  return (
    <div className="relative h-full w-full overflow-hidden bg-[#04121F]">
      <svg
        viewBox="0 0 1440 900"
        preserveAspectRatio="xMidYMid slice"
        className="h-full w-full opacity-80"
        aria-hidden="true"
      >
        <defs>
          <radialGradient id="ap-sea-glow" cx="68%" cy="42%" r="55%">
            <stop offset="0%" stopColor="#0FA3B1" stopOpacity="0.28" />
            <stop offset="60%" stopColor="#04121F" stopOpacity="0.05" />
            <stop offset="100%" stopColor="#04121F" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="river-stroke" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#2DE2E6" stopOpacity="0.95" />
            <stop offset="100%" stopColor="#7BD389" stopOpacity="0.45" />
          </linearGradient>
        </defs>
        <rect width="1440" height="900" fill="url(#ap-sea-glow)" />
        {/* Stylized AP coastline contour */}
        <path
          d="M 1180 60 C 1080 180, 1020 280, 990 360 C 950 440, 880 500, 860 610 C 835 720, 770 810, 720 890"
          fill="none"
          stroke="rgba(45, 226, 230, 0.28)"
          strokeWidth="1.5"
          strokeDasharray="6 6"
        />
        {/* Godavari flow line */}
        <path
          d="M 140 240 C 390 255, 620 295, 975 360"
          fill="none"
          stroke="url(#river-stroke)"
          strokeWidth="2.5"
        />
        {/* Krishna flow line */}
        <path
          d="M 100 540 C 360 515, 650 495, 885 565"
          fill="none"
          stroke="url(#river-stroke)"
          strokeWidth="2.5"
        />
        {/* Inter-basin transfer arc */}
        <path
          d="M 650 310 C 670 390, 690 450, 725 515"
          fill="none"
          stroke="#2DE2E6"
          strokeOpacity="0.45"
          strokeWidth="1.5"
          strokeDasharray="4 5"
        />
        {/* Tail-end stress node */}
        <circle cx="810" cy="705" r="5" fill="#FFB454" />
        <circle cx="810" cy="705" r="14" fill="none" stroke="#FFB454" strokeOpacity="0.38" />
        <circle cx="520" cy="508" r="6" fill="#2DE2E6" />
        <circle cx="560" cy="285" r="6" fill="#2DE2E6" />
      </svg>
    </div>
  );
}

export function SceneBackdrop({ sceneStateRef, onReady }: SceneBackdropProps) {
  const containerRef = React.useRef<HTMLDivElement | null>(null);
  const [tier, setTier] = React.useState<RenderTier | null>(null);
  const [tabHidden, setTabHidden] = React.useState(false);
  const [offscreen, setOffscreen] = React.useState(false);

  React.useEffect(() => {
    const caps = getDeviceCapabilities();
    setTier(caps.tier);
    if (caps.tier === "fallback") {
      onReady();
    }
  }, [onReady]);

  React.useEffect(() => {
    const handleVisibility = () => setTabHidden(document.hidden);
    handleVisibility();
    document.addEventListener("visibilitychange", handleVisibility);
    return () => document.removeEventListener("visibilitychange", handleVisibility);
  }, []);

  React.useEffect(() => {
    const node = containerRef.current;
    if (!node || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (entry) {
          setOffscreen(!entry.isIntersecting);
        }
      },
      { threshold: 0.01 }
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  // Keep pointer tracking lightweight via ref
  React.useEffect(() => {
    const onPointerMove = (e: PointerEvent) => {
      if (window.innerWidth === 0 || window.innerHeight === 0) return;
      sceneStateRef.current.pointerX = (e.clientX / window.innerWidth) * 2 - 1;
      sceneStateRef.current.pointerY = (e.clientY / window.innerHeight) * 2 - 1;
    };
    window.addEventListener("pointermove", onPointerMove, { passive: true });
    return () => window.removeEventListener("pointermove", onPointerMove);
  }, [sceneStateRef]);

  return (
    <div
      ref={containerRef}
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 z-0 overflow-hidden bg-[#04121F]"
    >
      {tier === "fallback" ? (
        <StaticHydroFallback />
      ) : tier === "high" || tier === "lite" ? (
        <WaterCanvas
          tier={tier}
          sceneStateRef={sceneStateRef}
          onReady={onReady}
          paused={tabHidden || offscreen}
        />
      ) : null}

      {/* Atmospheric vignette ensuring text legibility over luminous water shaders */}
      <div
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(circle at 72% 45%, rgba(4, 18, 31, 0.10) 0%, rgba(4, 18, 31, 0.62) 58%, rgba(4, 18, 31, 0.90) 100%)",
        }}
      />
      <div className="noise-overlay pointer-events-none absolute inset-0" />
    </div>
  );
}
