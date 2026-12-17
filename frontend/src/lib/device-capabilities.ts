export type RenderTier = "high" | "lite" | "fallback";

export interface DeviceCapabilities {
  webglSupported: boolean;
  isMobileViewport: boolean;
  isCoarsePointer: boolean;
  prefersReducedMotion: boolean;
  lowPowerHardware: boolean;
  tier: RenderTier;
}

export function detectWebGLSupport(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const canvas = document.createElement("canvas");
    const gl =
      canvas.getContext("webgl2", { failIfMajorPerformanceCaveat: false }) ||
      canvas.getContext("webgl", { failIfMajorPerformanceCaveat: false }) ||
      canvas.getContext("experimental-webgl");
    return Boolean(gl);
  } catch {
    return false;
  }
}

export function getDeviceCapabilities(): DeviceCapabilities {
  if (typeof window === "undefined") {
    return {
      webglSupported: true,
      isMobileViewport: false,
      isCoarsePointer: false,
      prefersReducedMotion: false,
      lowPowerHardware: false,
      tier: "high",
    };
  }

  const webglSupported = detectWebGLSupport();
  const isMobileViewport = window.innerWidth < 860;
  const isCoarsePointer = window.matchMedia("(pointer: coarse)").matches;
  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const nav = navigator as Navigator & {
    deviceMemory?: number;
    connection?: { saveData?: boolean };
  };

  const cores = nav.hardwareConcurrency ?? 8;
  const memory = nav.deviceMemory ?? 8;
  const saveData = Boolean(nav.connection?.saveData);
  const lowPowerHardware = cores <= 4 || memory <= 4 || saveData;

  let tier: RenderTier = "high";
  if (!webglSupported || prefersReducedMotion) {
    tier = "fallback";
  } else if (isMobileViewport || isCoarsePointer || lowPowerHardware) {
    tier = "lite";
  }

  return {
    webglSupported,
    isMobileViewport,
    isCoarsePointer,
    prefersReducedMotion,
    lowPowerHardware,
    tier,
  };
}
