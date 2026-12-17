"use client";

import * as React from "react";
import Link from "next/link";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en">
      <body className="m-0 flex min-h-screen items-center justify-center bg-[#04121F] px-6 text-[#ECF6FA] antialiased">
        <main className="w-full max-w-lg rounded-2xl border border-[#8FD6E8]/25 bg-[#071A2C] p-8 shadow-2xl">
          <p className="font-mono text-xs uppercase tracking-[0.2em] text-[#FFB454]">
            CRITICAL SHELL RECOVERY · HTTP 500
          </p>
          <h1 className="mt-2 text-2xl font-semibold text-[#ECF6FA]">
            Q-WATER AP encountered a shell error
          </h1>
          <p className="mt-3 text-sm leading-relaxed text-[#A5BED0]">
            Please retry loading the workspace. Water allocation approvals and telemetry ingestion
            continue independently under authorized human control.
          </p>
          {error?.digest ? (
            <p className="mt-3 rounded border border-[#8FD6E8]/15 bg-[#04121F] px-3 py-2 font-mono text-xs text-[#9BB4C7]">
              Digest: {error.digest}
            </p>
          ) : null}
          <div className="mt-6 flex gap-3">
            <button
              type="button"
              onClick={reset}
              className="rounded-lg bg-[#2DE2E6] px-4 py-2 text-sm font-semibold text-[#04121F]"
            >
              Reload workspace
            </button>
            <Link
              href="/"
              className="rounded-lg border border-[#8FD6E8]/30 px-4 py-2 text-sm text-[#ECF6FA] no-underline"
            >
              Home
            </Link>
          </div>
        </main>
      </body>
    </html>
  );
}
