"use client";

import * as React from "react";
import { AnimatePresence, motion } from "framer-motion";
import { useTranslations } from "next-intl";

export interface LoadingScreenProps {
  ready: boolean;
}

export function LoadingScreen({ ready }: LoadingScreenProps) {
  const t = useTranslations("loader");
  const [progress, setProgress] = React.useState(12);
  const [dismissed, setDismissed] = React.useState(false);

  React.useEffect(() => {
    if (typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setProgress(100);
      setDismissed(true);
      return;
    }
    if (dismissed) return;

    const interval = window.setInterval(() => {
      setProgress((prev) => {
        if (ready) return 100;
        if (prev >= 92) return prev;
        return Math.min(92, prev + Math.max(2, Math.round((92 - prev) * 0.16)));
      });
    }, 70);

    return () => window.clearInterval(interval);
  }, [ready, dismissed]);

  React.useEffect(() => {
    if (!ready) return;
    setProgress(100);
    const timer = window.setTimeout(() => setDismissed(true), 420);
    return () => window.clearTimeout(timer);
  }, [ready]);

  // Safety fail-open so slow devices are never trapped behind the loader
  React.useEffect(() => {
    const failsafe = window.setTimeout(() => {
      setProgress(100);
      setDismissed(true);
    }, 2200);
    return () => window.clearTimeout(failsafe);
  }, []);

  const fillY = 100 - progress;

  return (
    <AnimatePresence>
      {!dismissed ? (
        <motion.div
          role="status"
          aria-live="polite"
          aria-label={t("status")}
          initial={{ opacity: 1 }}
          exit={{ opacity: 0, transition: { duration: 0.55, ease: [0.22, 1, 0.36, 1] } }}
          className="fixed inset-0 z-[100] flex flex-col items-center justify-center bg-[#04121F] px-6 text-center"
        >
          <div className="relative flex flex-col items-center">
            {/* Water-fill basin emblem */}
            <div className="relative h-28 w-28 overflow-hidden rounded-full border border-[#8FD6E8]/25 bg-[#071A2C] shadow-[0_0_50px_rgba(45,226,230,0.14)]">
              <svg
                viewBox="0 0 100 100"
                className="h-full w-full"
                aria-hidden="true"
              >
                <defs>
                  <linearGradient id="qwater-fill-grad" x1="0%" y1="0%" x2="0%" y2="100%">
                    <stop offset="0%" stopColor="#2DE2E6" stopOpacity="0.92" />
                    <stop offset="100%" stopColor="#0FA3B1" stopOpacity="0.85" />
                  </linearGradient>
                  <clipPath id="qwater-basin-clip">
                    <circle cx="50" cy="50" r="48" />
                  </clipPath>
                </defs>
                <g clipPath="url(#qwater-basin-clip)">
                  <g
                    style={{
                      transform: `translateY(${fillY}px)`,
                      transition: "transform 220ms cubic-bezier(0.22, 1, 0.36, 1)",
                    }}
                  >
                    <path
                      d="M -20 6 Q -5 0, 10 6 T 40 6 T 70 6 T 100 6 T 130 6 L 130 120 L -20 120 Z"
                      fill="url(#qwater-fill-grad)"
                    />
                    <path
                      d="M -20 9 Q -5 14, 10 9 T 40 9 T 70 9 T 100 9 T 130 9 L 130 120 L -20 120 Z"
                      fill="#7FF3F6"
                      fillOpacity="0.3"
                    />
                  </g>
                </g>
                <circle
                  cx="50"
                  cy="50"
                  r="48"
                  fill="none"
                  stroke="rgba(143, 214, 232, 0.28)"
                  strokeWidth="1"
                />
              </svg>
              <span className="font-mono-tech absolute inset-0 flex items-center justify-center text-sm font-semibold tracking-wider text-[#ECF6FA] drop-shadow-[0_1px_6px_rgba(4,18,31,0.9)]">
                {progress}%
              </span>
            </div>

            <div className="mt-7 font-mono-tech text-[11px] uppercase tracking-[0.26em] text-[#2DE2E6]">
              {t("eyebrow")}
            </div>
            <p className="mt-2 max-w-xs text-xs text-[#9BB4C7]">
              {progress >= 100 ? t("ready") : t("status")}
            </p>

            {/* Thin precision 1px progress rule */}
            <div className="mt-5 h-px w-48 overflow-hidden bg-[#8FD6E8]/15">
              <div
                className="h-full bg-gradient-to-r from-[#0FA3B1] via-[#2DE2E6] to-[#7BD389] transition-[width] duration-150"
                style={{ width: `${progress}%` }}
              />
            </div>
          </div>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}
