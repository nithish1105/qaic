export function AppLoadingView() {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex min-h-screen flex-col items-center justify-center bg-[#04121F] px-6 text-[#ECF6FA]"
    >
      <div className="relative grid h-14 w-14 place-items-center rounded-xl border border-[#2DE2E6]/40 bg-[#071A2C] shadow-[0_0_28px_rgba(45,226,230,0.18)]">
        <span className="font-display text-2xl font-semibold text-[#2DE2E6]">Q</span>
      </div>
      <p className="mt-4 font-mono-tech text-xs uppercase tracking-[0.22em] text-[#9BB4C7]">
        Loading Q-WATER AP workspace...
      </p>
      <div className="mt-4 h-1 w-44 overflow-hidden rounded-full bg-[#0B243B]">
        <div className="h-full w-2/3 animate-pulse rounded-full bg-gradient-to-r from-[#0FA3B1] via-[#2DE2E6] to-[#7BD389]" />
      </div>
    </div>
  );
}
