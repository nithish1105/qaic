"use client";

export interface OfflineDraftPayload {
  client_draft_id: string;
  village_lgd_code: number;
  request_type:
    | "irrigation_release"
    | "canal_repair"
    | "tail_end_deficit"
    | "verification"
    | "low_rainfall"
    | "pump_failure"
    | "crop_stage_critical"
    | "delayed_canal_supply"
    | "other";
  crop_name?: string;
  affected_area_acres?: number;
  requested_volume_mcm?: number;
  crop_stage_note?: string;
  urgency_level?: "normal" | "high" | "critical";
  soil_report_id?: string;
  description: string;
  evidence_gps?: { lat: number; lon: number; consent_given: boolean; captured_at: string } | null;
  submit_when_synced: boolean;
  saved_at: string;
}

const DASHBOARD_CACHE_KEY = "qwater_farmer_dashboard_snapshot_v1";
const DRAFT_QUEUE_KEY = "qwater_farmer_offline_drafts_v1";

export function cacheDashboardSnapshot(userId: string, data: unknown): void {
  if (typeof window === "undefined") return;
  try {
    localStorage.setItem(
      `${DASHBOARD_CACHE_KEY}:${userId}`,
      JSON.stringify({ cachedAt: new Date().toISOString(), data })
    );
  } catch {
    // Storage full or unavailable
  }
}

export function loadDashboardSnapshot<T>(userId: string): { cachedAt: string; data: T } | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem(`${DASHBOARD_CACHE_KEY}:${userId}`);
    if (!raw) return null;
    return JSON.parse(raw) as { cachedAt: string; data: T };
  } catch {
    return null;
  }
}

export function listOfflineDrafts(userId: string): OfflineDraftPayload[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = localStorage.getItem(`${DRAFT_QUEUE_KEY}:${userId}`);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as OfflineDraftPayload[]) : [];
  } catch {
    return [];
  }
}

export function enqueueOfflineDraft(userId: string, draft: OfflineDraftPayload): OfflineDraftPayload[] {
  const existing = listOfflineDrafts(userId).filter((d) => d.client_draft_id !== draft.client_draft_id);
  const next = [draft, ...existing].slice(0, 15);
  try {
    localStorage.setItem(`${DRAFT_QUEUE_KEY}:${userId}`, JSON.stringify(next));
  } catch {
    // Ignore storage error
  }
  return next;
}

export function removeOfflineDraft(userId: string, clientDraftId: string): OfflineDraftPayload[] {
  const next = listOfflineDrafts(userId).filter((d) => d.client_draft_id !== clientDraftId);
  try {
    localStorage.setItem(`${DRAFT_QUEUE_KEY}:${userId}`, JSON.stringify(next));
  } catch {
    // Ignore storage error
  }
  return next;
}

/** Compress large mobile camera photos cleanly before upload on low-bandwidth rural networks. */
export async function compressImageForUpload(
  file: File,
  options: { maxWidth?: number; quality?: number } = {}
): Promise<File> {
  if (file.type === "application/pdf" || !file.type.startsWith("image/") || file.size < 350 * 1024) {
    return file;
  }
  const maxWidth = options.maxWidth ?? 1400;
  const quality = options.quality ?? 0.84;

  return new Promise((resolve) => {
    const img = new Image();
    const url = URL.createObjectURL(file);
    img.onload = () => {
      try {
        const scale = img.width > maxWidth ? maxWidth / img.width : 1;
        const w = Math.max(320, Math.round(img.width * scale));
        const h = Math.max(320, Math.round(img.height * scale));
        const canvas = document.createElement("canvas");
        canvas.width = w;
        canvas.height = h;
        const ctx = canvas.getContext("2d");
        if (!ctx) {
          URL.revokeObjectURL(url);
          resolve(file);
          return;
        }
        ctx.drawImage(img, 0, 0, w, h);
        canvas.toBlob(
          (blob) => {
            URL.revokeObjectURL(url);
            if (!blob || blob.size >= file.size) {
              resolve(file);
              return;
            }
            const cleanName = file.name.replace(/\.[^.]+$/, "") + ".jpg";
            resolve(new File([blob], cleanName, { type: "image/jpeg" }));
          },
          "image/jpeg",
          quality
        );
      } catch {
        URL.revokeObjectURL(url);
        resolve(file);
      }
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      resolve(file);
    };
    img.src = url;
  });
}

export function registerFarmerServiceWorker(): void {
  if (typeof window !== "undefined" && "serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => undefined);
  }
}
