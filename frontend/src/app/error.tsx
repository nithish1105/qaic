"use client";

import * as React from "react";
import Link from "next/link";
import { AlertTriangle, ArrowLeft, RefreshCw } from "lucide-react";

export default function AppError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  React.useEffect(() => {
    if (error?.digest) {
      console.error("Q-WATER AP route error:", error.digest);
    }
  }, [error]);

  return (
    <main className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[#04121F] px-6 py-16 text-[#ECF6FA]">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(circle at 25% 20%, rgba(45, 226, 230, 0.14), transparent 45%), radial-gradient(circle at 80% 80%, rgba(255, 180, 84, 0.10), transparent 45%)",
        }}
      />
      <section className="relative z-10 w-full max-w-xl rounded-2xl border border-[#8FD6E8]/25 bg-[#071A2C]/90 p-8 shadow-2xl backdrop-blur-xl">
        <div className="flex items-center gap-3">
          <span className="grid h-10 w-10 place-items-center rounded-lg border border-[#FFB454]/45 bg-[#FFB454]/12 text-[#FFB454]">
            <AlertTriangle className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <p className="font-mono-tech text-[11px] uppercase tracking-[0.2em] text-[#FFB454]">
              HTTP 500 · Q-WATER AP
            </p>
            <h1 className="font-display text-2xl font-medium text-[#ECF6FA]">
              Unable to complete this view
            </h1>
          </div>
        </div>

        <p className="mt-4 text-sm leading-relaxed text-[#A5BED0]">
          An unexpected application error interrupted rendering. Approved schedules, audit records,
          and backend state remain intact. No automated dam or canal operations exist in this system.
        </p>

        {error?.digest ? (
          <p className="mt-3 rounded-lg border border-[#8FD6E8]/15 bg-[#04121F]/70 px-3 py-2 font-mono-tech text-xs text-[#9BB4C7]">
            Error digest: {error.digest}
          </p>
        ) : null}

        <div className="mt-6 flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={reset}
            className="inline-flex items-center gap-2 rounded-lg bg-[#2DE2E6] px-4 py-2.5 text-sm font-semibold text-[#04121F] transition hover:bg-[#59ECF0]"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            <span>Retry view</span>
          </button>
          <Link
            href="/"
            className="inline-flex items-center gap-2 rounded-lg border border-[#8FD6E8]/30 bg-[#04121F]/70 px-4 py-2.5 text-sm text-[#ECF6FA] transition hover:border-[#2DE2E6]/60"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            <span>Return home</span>
          </Link>
        </div>
      </section>
    </main>
  );
}
