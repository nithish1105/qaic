import Link from "next/link";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main className="flex min-h-screen flex-col items-start justify-center bg-[#04121F] px-6 py-24 text-[#ECF6FA] sm:px-12">
      <div className="mx-auto w-full max-w-3xl">
        <div
          aria-hidden="true"
          className="font-display text-7xl font-normal tracking-tight text-[#2DE2E6]/45 sm:text-9xl"
        >
          404
        </div>
        <p className="font-mono-tech mt-2 text-xs uppercase tracking-[0.22em] text-[#2DE2E6]">
          ROUTE UNAVAILABLE
        </p>
        <h1 className="font-display mt-4 text-3xl text-[#ECF6FA] sm:text-5xl">
          This channel is not connected.
        </h1>
        <p className="mt-3 max-w-md text-sm leading-relaxed text-[#A5BED0] sm:text-base">
          Check the address or return to the Q-WATER AP overview and portals.
        </p>
        <div className="mt-8 flex flex-wrap gap-3">
          <Button asChild variant="amber" size="md">
            <Link href="/">Return to Q-WATER AP</Link>
          </Button>
          <Button asChild variant="aqua" size="md">
            <Link href="/admin" prefetch={false}>Admin portal</Link>
          </Button>
        </div>
      </div>
    </main>
  );
}
