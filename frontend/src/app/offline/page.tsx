import type { Metadata } from "next";
import Link from "next/link";
import { WifiOff, Sprout, ArrowLeft } from "lucide-react";

export const metadata: Metadata = {
  title: "Q-WATER AP — Offline Mode",
  description: "Cached village water allocation and draft petition support while offline.",
};

export default function OfflinePage() {
  return (
    <main className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[#04121F] px-6 py-14 text-[#ECF6FA]">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(circle at 22% 24%, rgba(45, 226, 230, 0.14), transparent 45%), radial-gradient(circle at 78% 76%, rgba(123, 211, 137, 0.12), transparent 45%)",
        }}
      />
      <section className="relative z-10 w-full max-w-lg rounded-2xl border border-[#8FD6E8]/25 bg-[#071A2C]/90 p-7 shadow-2xl backdrop-blur-xl sm:p-8">
        <div className="flex items-center gap-3">
          <span className="grid h-11 w-11 place-items-center rounded-xl border border-[#FFB454]/45 bg-[#FFB454]/12 text-[#FFB454]">
            <WifiOff className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <p className="font-mono-tech text-[11px] uppercase tracking-[0.2em] text-[#FFB454]">
              OFFLINE TELEMETRY MODE
            </p>
            <h1 className="font-display text-2xl font-medium text-[#ECF6FA]">
              No internet connection detected
            </h1>
          </div>
        </div>

        <p className="mt-4 text-sm leading-relaxed text-[#A5BED0]">
          Your device is currently offline. Previously viewed village allocations, water-source
          details, and locally saved draft petitions remain stored on your phone and will sync once
          connectivity returns.
        </p>

        <p className="mt-2 text-xs text-[#9BB4C7]">
          ఇంటర్నెట్ కనెక్షన్ లేదు — మీ సేవ్ చేసిన గ్రామం నీటి వివరాలు మరియు డ్రాఫ్ట్ అభ్యర్థనలు ఆఫ్‌లైన్‌లో అందుబాటులో ఉంటాయి.
        </p>

        <div className="mt-6 flex flex-wrap gap-3">
          <Link
            href="/farmer"
            prefetch={false}
            className="inline-flex items-center gap-2 rounded-lg bg-[#2DE2E6] px-4 py-2.5 text-sm font-semibold text-[#04121F] transition hover:bg-[#59ECF0]"
          >
            <Sprout className="h-4 w-4" aria-hidden="true" />
            <span>Open cached Farmer Portal</span>
          </Link>
          <Link
            href="/"
            className="inline-flex items-center gap-2 rounded-lg border border-[#8FD6E8]/30 bg-[#04121F]/70 px-4 py-2.5 text-sm text-[#ECF6FA] transition hover:border-[#2DE2E6]/60"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            <span>Home</span>
          </Link>
        </div>
      </section>
    </main>
  );
}
