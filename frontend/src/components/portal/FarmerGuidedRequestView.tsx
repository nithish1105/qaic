"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Camera,
  CheckCircle2,
  CloudRain,
  Droplets,
  Gauge,
  MapPin,
  Save,
  Send,
  ShieldCheck,
  Sprout,
  Wrench,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { FarmerShell } from "@/components/portal/FarmerShell";
import { ApiError, apiClient, type AuthUserSummary, type SoilReportItem, type SoilUploadResponse } from "@/lib/api";
import { compressImageForUpload, enqueueOfflineDraft } from "@/lib/pwa/farmerOfflineStore";

type ReasonType =
  | "crop_stage_critical"
  | "delayed_canal_supply"
  | "low_rainfall"
  | "pump_failure"
  | "canal_repair"
  | "verification";

const REASONS: Array<{ id: ReasonType; icon: React.ComponentType<{ className?: string }> }> = [
  { id: "crop_stage_critical", icon: Sprout },
  { id: "delayed_canal_supply", icon: Droplets },
  { id: "low_rainfall", icon: CloudRain },
  { id: "pump_failure", icon: Gauge },
  { id: "canal_repair", icon: Wrench },
  { id: "verification", icon: ShieldCheck },
];

export function FarmerGuidedRequestView() {
  const t = useTranslations("farmerPortal");
  const router = useRouter();
  const params = useSearchParams();
  const editId = params.get("edit");
  const initialStepParam = Number(params.get("step") || "1");
  const prefillFlag = params.get("prefill") === "1";
  const prefillReason = params.get("reason") as ReasonType | null;
  const prefillCrop = params.get("crop");
  const prefillAcres = params.get("acres");

  const [user, setUser] = React.useState<AuthUserSummary | null>(null);
  const [step, setStep] = React.useState<number>(initialStepParam >= 1 && initialStepParam <= 4 ? initialStepParam : 1);
  const [reason, setReason] = React.useState<ReasonType>(
    prefillFlag && prefillReason && REASONS.some((r) => r.id === prefillReason) ? prefillReason : "crop_stage_critical"
  );
  const [cropName, setCropName] = React.useState(prefillFlag && prefillCrop ? prefillCrop : "Paddy");
  const [acres, setAcres] = React.useState(prefillFlag && prefillAcres ? prefillAcres : "4.0");
  const [tankerLoads, setTankerLoads] = React.useState("2500"); // 2500 tankers * 10 m3 = 25,000 m3 = 0.025 MCM
  const [urgency, setUrgency] = React.useState<"normal" | "high" | "critical">("normal");
  const [details, setDetails] = React.useState("");

  // Soil card + OCR confirmation
  const [soilFileRes, setSoilFileRes] = React.useState<SoilUploadResponse | null>(null);
  const [linkedSoil, setLinkedSoil] = React.useState<SoilReportItem | null>(null);
  const [uploadingSoil, setUploadingSoil] = React.useState(false);
  const [soilPh, setSoilPh] = React.useState("");
  const [soilEc, setSoilEc] = React.useState("");
  const [soilOc, setSoilOc] = React.useState("");
  const [soilTexture, setSoilTexture] = React.useState("");
  const [soilConfirmed, setSoilConfirmed] = React.useState(false);

  // Field photo + opt-in GPS
  const [fieldPhoto, setFieldPhoto] = React.useState<File | null>(null);
  const [shareGps, setShareGps] = React.useState(false);
  const [gpsPin, setGpsPin] = React.useState<{ lat: number; lon: number; consent_given: boolean; captured_at: string } | null>(null);

  const [submitting, setSubmitting] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [successMsg, setSuccessMsg] = React.useState<string | null>(null);

  React.useEffect(() => {
    let active = true;
    async function boot() {
      try {
        const me = await apiClient.getMe();
        if (!active) return;
        if (me.role !== "farmer") {
          router.replace("/admin");
          return;
        }
        setUser(me);
        if (me.verification_status !== "verified" && !editId) {
          setReason("verification");
        }
        if (editId) {
          const list = await apiClient.listRequests();
          const target = list.items.find((x) => x.id === editId);
          if (target) {
            if (
              target.request_type === "crop_stage_critical" ||
              target.request_type === "delayed_canal_supply" ||
              target.request_type === "low_rainfall" ||
              target.request_type === "pump_failure" ||
              target.request_type === "canal_repair" ||
              target.request_type === "verification"
            ) {
              setReason(target.request_type);
            }
            if (target.crop_name) setCropName(target.crop_name);
            if (target.affected_area_acres) setAcres(String(target.affected_area_acres));
            if (target.requested_volume_mcm) {
              setTankerLoads(String(Math.max(10, Math.round((target.requested_volume_mcm * 1e6) / 10))));
            }
            if (target.urgency_level === "high" || target.urgency_level === "critical") {
              setUrgency(target.urgency_level);
            }
            setDetails(target.description);
            if (target.status === "needs_more_info") setStep(4);
          }
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.replace("/login?next=/farmer/request");
        }
      }
    }
    void boot();
    return () => {
      active = false;
    };
  }, [editId, router]);

  function estimateMcm(): number | null {
    if (reason === "verification" || reason === "canal_repair") return null;
    const tNum = Number(tankerLoads);
    if (!Number.isFinite(tNum) || tNum <= 0) return 0.025;
    return Number(((tNum * 10) / 1e6).toFixed(4));
  }

  async function handleSoilUpload(file: File, forceLowQuality = false) {
    setError(null);
    setUploadingSoil(true);
    try {
      const prepared = await compressImageForUpload(file);
      const res = await apiClient.uploadSoilReport(prepared, {
        village_lgd_code: user?.village_lgd_code ?? undefined,
        allow_low_quality: forceLowQuality,
        manual_ph: soilPh ? Number(soilPh) : undefined,
        manual_ec_ds_m: soilEc ? Number(soilEc) : undefined,
        manual_soil_texture: soilTexture || undefined,
      });
      setSoilFileRes(res);
      if (res.saved && res.soil_report) {
        const sr = res.soil_report;
        setLinkedSoil(sr);
        setSoilConfirmed(false);
        const f = sr.extracted_fields || {};
        setSoilPh(f.ph !== undefined ? String(f.ph) : "");
        setSoilEc(f.ec_ds_m !== undefined ? String(f.ec_ds_m) : "");
        setSoilOc(f.organic_carbon_pct !== undefined ? String(f.organic_carbon_pct) : "");
        setSoilTexture(f.soil_texture !== undefined ? String(f.soil_texture) : "");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not upload soil card.");
    } finally {
      setUploadingSoil(false);
    }
  }

  async function handleConfirmSoilCorrection() {
    if (!linkedSoil) return;
    setError(null);
    try {
      const updated = await apiClient.submitFarmerSoilCorrection(linkedSoil.id, {
        corrected_fields: {
          ...(soilPh ? { ph: Number(soilPh) } : {}),
          ...(soilEc ? { ec_ds_m: Number(soilEc) } : {}),
          ...(soilOc ? { organic_carbon_pct: Number(soilOc) } : {}),
          ...(soilTexture ? { soil_texture: soilTexture } : {}),
        },
        notes: "Reviewed & confirmed on farmer mobile screen",
      });
      setLinkedSoil(updated);
      setSoilConfirmed(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save card confirmation.");
    }
  }

  function handleGpsToggle(checked: boolean) {
    setShareGps(checked);
    if (!checked) {
      setGpsPin(null);
      return;
    }
    if (typeof navigator !== "undefined" && navigator.geolocation) {
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          setGpsPin({
            lat: Number(pos.coords.latitude.toFixed(5)),
            lon: Number(pos.coords.longitude.toFixed(5)),
            consent_given: true,
            captured_at: new Date().toISOString(),
          });
        },
        () => {
          setShareGps(false);
          setGpsPin(null);
        },
        { timeout: 6000 }
      );
    }
  }

  async function handleFinalAction(isDraft: boolean) {
    if (!user?.village_lgd_code) return;
    setError(null);
    setSubmitting(true);
    const cleanDesc =
      details.trim().length >= 5
        ? details.trim()
        : `${reason.replaceAll("_", " ")} request for ${cropName || "crop"} (${acres || "field"} acres).`;
    const volMcm = estimateMcm();

    // Save locally offline if connection is down
    if (typeof navigator !== "undefined" && !navigator.onLine) {
      enqueueOfflineDraft(user.id, {
        client_draft_id: `offline-${Date.now()}`,
        village_lgd_code: user.village_lgd_code,
        request_type: reason,
        crop_name: cropName || undefined,
        affected_area_acres: acres ? Number(acres) : undefined,
        requested_volume_mcm: volMcm ?? undefined,
        urgency_level: urgency,
        soil_report_id: linkedSoil?.id,
        description: cleanDesc,
        evidence_gps: gpsPin,
        submit_when_synced: !isDraft,
        saved_at: new Date().toISOString(),
      });
      setSubmitting(false);
      setSuccessMsg("Saved offline on your device. It will send automatically once internet returns.");
      setTimeout(() => router.push("/farmer"), 1200);
      return;
    }

    try {
      let savedId = editId;
      if (editId) {
        const up = await apiClient.updateFarmerRequest(editId, {
          request_type: reason,
          crop_name: cropName || null,
          affected_area_acres: acres ? Number(acres) : null,
          requested_volume_mcm: volMcm,
          urgency_level: urgency,
          soil_report_id: linkedSoil?.id ?? null,
          description: cleanDesc,
          evidence_gps: gpsPin,
          submit_now: !isDraft,
        });
        savedId = up.id;
      } else {
        const idemKey = `req-${user.id}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
        const created = await apiClient.createRequest(
          {
            village_lgd_code: user.village_lgd_code,
            request_type: reason,
            crop_name: cropName || null,
            affected_area_acres: acres ? Number(acres) : null,
            requested_volume_mcm: volMcm,
            urgency_level: urgency,
            soil_report_id: linkedSoil?.id ?? null,
            description: cleanDesc,
            evidence_gps: gpsPin,
            is_draft: isDraft,
          },
          idemKey
        );
        savedId = created.id;
      }

      if (fieldPhoto && savedId) {
        const compressed = await compressImageForUpload(fieldPhoto);
        await apiClient.uploadRequestAttachment(savedId, compressed);
      }

      setSuccessMsg(isDraft ? "Draft saved." : "Request sent to water officer.");
      setTimeout(() => router.push("/farmer"), 900);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send request.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <FarmerShell user={user}>
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <span className="font-mono-tech text-[11px] uppercase tracking-wider text-[#2DE2E6]">
              {t("requestFlow.stepOf", { step })}
            </span>
            <h1 className="font-display text-2xl font-semibold text-[#ECF6FA]">{t("requestFlow.title")}</h1>
          </div>
          <Button type="button" variant="outline" size="sm" onClick={() => router.push("/farmer")}>
            <ArrowLeft className="mr-1 h-4 w-4" aria-hidden="true" />
            Home
          </Button>
        </div>

        {/* 4-Step Progress Bar */}
        <div className="grid grid-cols-4 gap-1.5">
          {[1, 2, 3, 4].map((n) => (
            <div
              key={n}
              className={`h-2 rounded-full ${n <= step ? "bg-[#2DE2E6]" : "bg-[#071A2C]"}`}
            />
          ))}
        </div>

        {error ? (
          <div role="alert" className="rounded-xl border border-red-400/45 bg-red-950/40 p-3 text-sm text-red-200">
            {error}
          </div>
        ) : null}
        {successMsg ? (
          <div role="status" className="rounded-xl border border-[#7BD389]/45 bg-[#7BD389]/15 p-3 text-sm text-[#9FE4AA]">
            {successMsg}
          </div>
        ) : null}

        {/* STEP 1: Why */}
        {step === 1 ? (
          <section className="q-farmer-card space-y-3 rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4">
            <h2 className="text-base font-semibold text-[#ECF6FA]">{t("requestFlow.q1Title")}</h2>
            <div className="space-y-2.5">
              {REASONS.map((item) => {
                const Icon = item.icon;
                const active = reason === item.id;
                const lockedUnverified =
                  user?.verification_status !== "verified" && item.id !== "verification";
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setReason(item.id)}
                    className={`flex min-h-[54px] w-full items-center gap-3 rounded-xl border px-3.5 py-2.5 text-left text-sm transition-colors ${
                      active
                        ? "border-[#2DE2E6] bg-[#2DE2E6]/18 text-[#ECF6FA]"
                        : "border-[#8FD6E8]/20 bg-[#04121F] text-[#B7CEDA]"
                    }`}
                  >
                    <Icon className="h-5 w-5 shrink-0 text-[#2DE2E6]" aria-hidden="true" />
                    <div className="flex-1">
                      <span className="block font-medium">{t(`requestFlow.reasons.${item.id}`)}</span>
                      {lockedUnverified ? (
                        <span className="text-[11px] text-[#FFB454]">
                          (Pending farmer verification — you can save as Draft)
                        </span>
                      ) : null}
                    </div>
                  </button>
                );
              })}
            </div>
            <Button type="button" onClick={() => setStep(2)} className="min-h-[48px] w-full">
              <span>{t("requestFlow.nextBtn")}</span>
              <ArrowRight className="ml-1.5 h-4 w-4" aria-hidden="true" />
            </Button>
          </section>
        ) : null}

        {/* STEP 2: Crop & Amount */}
        {step === 2 ? (
          <section className="q-farmer-card space-y-3.5 rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4">
            <h2 className="text-base font-semibold text-[#ECF6FA]">{t("requestFlow.q2Title")}</h2>

            <div>
              <label htmlFor="crop-in" className="block text-xs font-medium text-[#B7CEDA]">
                {t("requestFlow.cropNameLabel")}
              </label>
              <input
                id="crop-in"
                type="text"
                value={cropName}
                onChange={(e) => setCropName(e.target.value)}
                className="mt-1 min-h-[46px] w-full rounded-xl border border-[#8FD6E8]/30 bg-[#04121F] px-3 text-sm text-[#ECF6FA]"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="acres-in" className="block text-xs font-medium text-[#B7CEDA]">
                  {t("requestFlow.acresLabel")}
                </label>
                <input
                  id="acres-in"
                  type="number"
                  step="0.5"
                  min="0.5"
                  value={acres}
                  onChange={(e) => {
                    setAcres(e.target.value);
                    const ac = Number(e.target.value);
                    if (Number.isFinite(ac) && ac > 0) {
                      setTankerLoads(String(Math.round(ac * 600))); // ~6,000 m3 per acre supplement ~ 600 10k-L tankers
                    }
                  }}
                  className="mt-1 min-h-[46px] w-full rounded-xl border border-[#8FD6E8]/30 bg-[#04121F] px-3 text-sm text-[#ECF6FA]"
                />
              </div>

              <div>
                <label htmlFor="urgency-in" className="block text-xs font-medium text-[#B7CEDA]">
                  {t("requestFlow.urgencyLabel")}
                </label>
                <select
                  id="urgency-in"
                  value={urgency}
                  onChange={(e) => setUrgency(e.target.value as "normal" | "high" | "critical")}
                  className="mt-1 min-h-[46px] w-full rounded-xl border border-[#8FD6E8]/30 bg-[#04121F] px-3 text-sm text-[#ECF6FA]"
                >
                  <option value="normal">Normal turn</option>
                  <option value="high">Crop stressed</option>
                  <option value="critical">Critical drying</option>
                </select>
              </div>
            </div>

            {reason !== "verification" && reason !== "canal_repair" ? (
              <div>
                <label htmlFor="tankers-in" className="block text-xs font-medium text-[#B7CEDA]">
                  {t("requestFlow.volumeLabel")}
                </label>
                <input
                  id="tankers-in"
                  type="number"
                  step="100"
                  min="100"
                  value={tankerLoads}
                  onChange={(e) => setTankerLoads(e.target.value)}
                  className="mt-1 min-h-[46px] w-full rounded-xl border border-[#8FD6E8]/30 bg-[#04121F] px-3 text-sm text-[#ECF6FA]"
                />
                <p className="mt-1 text-xs text-[#7BD389]">
                  ≈ {(Number(tankerLoads || 0) * 10).toLocaleString()} m³ ({estimateMcm()} MCM)
                </p>
              </div>
            ) : null}

            <div>
              <label htmlFor="details-in" className="block text-xs font-medium text-[#B7CEDA]">
                {t("requestFlow.detailsLabel")}
              </label>
              <textarea
                id="details-in"
                rows={3}
                value={details}
                onChange={(e) => setDetails(e.target.value)}
                placeholder="Near culvert #4, tail distributary turn delayed 5 days..."
                className="mt-1 w-full rounded-xl border border-[#8FD6E8]/30 bg-[#04121F] p-3 text-sm text-[#ECF6FA]"
              />
            </div>

            <div className="flex gap-2">
              <Button type="button" variant="outline" onClick={() => setStep(1)} className="min-h-[48px] flex-1">
                {t("requestFlow.backBtn")}
              </Button>
              <Button type="button" onClick={() => setStep(3)} className="min-h-[48px] flex-1">
                {t("requestFlow.nextBtn")}
              </Button>
            </div>
          </section>
        ) : null}

        {/* STEP 3: Optional Soil Card OCR & Field Photo */}
        {step === 3 ? (
          <section className="q-farmer-card space-y-4 rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4">
            <h2 className="text-base font-semibold text-[#ECF6FA]">{t("requestFlow.q3Title")}</h2>

            {/* Soil Health Card Upload + Quality Gate + OCR Confirm */}
            <div className="space-y-3 rounded-xl border border-[#7BD389]/35 bg-[#04121F] p-3.5">
              <label htmlFor="soil-card-file" className="block text-xs font-semibold text-[#9FE4AA]">
                Soil Health Card Photo or PDF (Optional)
              </label>
              <input
                id="soil-card-file"
                type="file"
                accept="image/png,image/jpeg,application/pdf"
                disabled={uploadingSoil}
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void handleSoilUpload(f, false);
                }}
                className="block w-full text-xs text-[#B7CEDA] file:mr-3 file:min-h-[40px] file:rounded-lg file:border-0 file:bg-[#2DE2E6] file:px-3 file:font-semibold file:text-[#04121F]"
              />
              {uploadingSoil ? <p className="text-xs text-[#2DE2E6]">Checking image & reading fields...</p> : null}

              {/* Quality Gate Gentle Retake Card */}
              {soilFileRes && !soilFileRes.saved && !soilFileRes.quality_gate.passed ? (
                <div className="space-y-2 rounded-xl border border-[#FFB454]/55 bg-[#FFB454]/12 p-3 text-xs text-[#FFD89A]">
                  <p className="flex items-center gap-1.5 font-semibold">
                    <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
                    <span>{t("requestFlow.soilRetakeTitle")}</span>
                  </p>
                  <ul className="space-y-1">
                    {soilFileRes.retake_tips.map((tip, i) => (
                      <li key={i}>• {tip}</li>
                    ))}
                  </ul>
                  <p className="text-[11px] opacity-85">
                    Pick a clearer file above, or enter pH manually right below if card is worn.
                  </p>
                </div>
              ) : null}

              {/* OCR Extracted Fields Confirmation Screen */}
              {linkedSoil ? (
                <div className="space-y-2.5 rounded-xl border border-[#2DE2E6]/35 bg-[#071A2C] p-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[#2DE2E6]">{t("requestFlow.soilConfirmTitle")}</span>
                    <span className="rounded bg-[#FFB454]/15 px-2 py-0.5 font-mono-tech text-[10px] text-[#FFB454]">
                      demo-validated OCR
                    </span>
                  </div>
                  <p className="text-[11px] text-[#A5BED0]">{linkedSoil.assist_note}</p>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label htmlFor="soil-ocr-ph" className="text-[10px] text-[#9BB4C7]">
                        pH ({Math.round(((linkedSoil.ocr_field_confidences?.ph ?? 0) as number) * 100)}%)
                      </label>
                      <input
                        id="soil-ocr-ph"
                        type="text"
                        value={soilPh}
                        onChange={(e) => setSoilPh(e.target.value)}
                        className="mt-0.5 min-h-[40px] w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 text-xs text-[#ECF6FA]"
                      />
                    </div>
                    <div>
                      <label htmlFor="soil-ocr-ec" className="text-[10px] text-[#9BB4C7]">
                        EC dS/m ({Math.round(((linkedSoil.ocr_field_confidences?.ec_ds_m ?? 0) as number) * 100)}%)
                      </label>
                      <input
                        id="soil-ocr-ec"
                        type="text"
                        value={soilEc}
                        onChange={(e) => setSoilEc(e.target.value)}
                        className="mt-0.5 min-h-[40px] w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 text-xs text-[#ECF6FA]"
                      />
                    </div>
                    <div>
                      <label htmlFor="soil-ocr-oc" className="text-[10px] text-[#9BB4C7]">Organic Carbon %</label>
                      <input
                        id="soil-ocr-oc"
                        type="text"
                        value={soilOc}
                        onChange={(e) => setSoilOc(e.target.value)}
                        className="mt-0.5 min-h-[40px] w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 text-xs text-[#ECF6FA]"
                      />
                    </div>
                    <div>
                      <label htmlFor="soil-ocr-texture" className="text-[10px] text-[#9BB4C7]">Soil Texture</label>
                      <input
                        id="soil-ocr-texture"
                        type="text"
                        value={soilTexture}
                        onChange={(e) => setSoilTexture(e.target.value)}
                        className="mt-0.5 min-h-[40px] w-full rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-2.5 text-xs text-[#ECF6FA]"
                      />
                    </div>
                  </div>
                  <Button type="button" size="sm" onClick={() => void handleConfirmSoilCorrection()} className="min-h-[40px] w-full">
                    <CheckCircle2 className="mr-1.5 h-4 w-4" aria-hidden="true" />
                    {soilConfirmed ? "Confirmed" : t("requestFlow.confirmSoilBtn")}
                  </Button>
                </div>
              ) : null}
            </div>

            {/* Optional Field Photo + Optional Consented GPS */}
            <div className="space-y-2.5 rounded-xl border border-[#8FD6E8]/20 bg-[#04121F] p-3.5 text-xs">
              <label htmlFor="field-photo-file" className="flex items-center gap-1.5 font-medium text-[#ECF6FA]">
                <Camera className="h-4 w-4 text-[#2DE2E6]" aria-hidden="true" />
                <span>Crop / Canal Photo (Optional)</span>
              </label>
              <input
                id="field-photo-file"
                type="file"
                accept="image/png,image/jpeg,application/pdf"
                onChange={(e) => setFieldPhoto(e.target.files?.[0] || null)}
                className="block w-full text-xs text-[#B7CEDA] file:mr-3 file:min-h-[38px] file:rounded-lg file:border-0 file:bg-[#071A2C] file:px-3 file:text-[#2DE2E6]"
              />
              <label className="flex items-center gap-2 pt-1 text-xs text-[#B7CEDA]">
                <input
                  type="checkbox"
                  checked={shareGps}
                  onChange={(e) => handleGpsToggle(e.target.checked)}
                  className="h-5 w-5 accent-[#2DE2E6]"
                />
                <MapPin className="h-4 w-4 shrink-0 text-[#FFB454]" aria-hidden="true" />
                <span>{t("requestFlow.gpsToggle")}</span>
              </label>
              {gpsPin ? (
                <p className="font-mono-tech text-[10px] text-[#7BD389]">
                  GPS recorded: {gpsPin.lat}, {gpsPin.lon}
                </p>
              ) : null}
            </div>

            <div className="flex gap-2">
              <Button type="button" variant="outline" onClick={() => setStep(2)} className="min-h-[48px] flex-1">
                {t("requestFlow.backBtn")}
              </Button>
              <Button type="button" onClick={() => setStep(4)} className="min-h-[48px] flex-1">
                {t("requestFlow.nextBtn")}
              </Button>
            </div>
          </section>
        ) : null}

        {/* STEP 4: Review & Submit or Save Draft */}
        {step === 4 ? (
          <section className="q-farmer-card space-y-4 rounded-2xl border border-[#2DE2E6]/40 bg-[#071A2C] p-4">
            <h2 className="text-base font-semibold text-[#2DE2E6]">{t("requestFlow.q4Title")}</h2>

            <div className="space-y-2 rounded-xl bg-[#04121F] p-3.5 text-sm">
              <p>
                <span className="text-[#9BB4C7]">Village: </span>
                <strong>{user?.village_name_en || user?.village_lgd_code}</strong>
              </p>
              <p>
                <span className="text-[#9BB4C7]">Reason: </span>
                <strong>{t(`requestFlow.reasons.${reason}`)}</strong>
              </p>
              <p>
                <span className="text-[#9BB4C7]">Crop / Acres: </span>
                <strong>{cropName} · {acres} acres</strong>
              </p>
              {estimateMcm() ? (
                <p>
                  <span className="text-[#9BB4C7]">Requested extra water: </span>
                  <strong>~{(Number(tankerLoads || 0) * 10).toLocaleString()} m³ ({estimateMcm()} MCM)</strong>
                </p>
              ) : null}
              {linkedSoil ? (
                <p className="text-[#7BD389]">Attached Soil Report: {linkedSoil.reference_code}</p>
              ) : null}
              {fieldPhoto ? <p className="text-[#2DE2E6]">Field photo: {fieldPhoto.name}</p> : null}
            </div>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <Button type="button" variant="outline" onClick={() => setStep(3)} className="min-h-[48px]">
                {t("requestFlow.backBtn")}
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={submitting}
                onClick={() => void handleFinalAction(true)}
                className="min-h-[48px]"
              >
                <Save className="mr-1.5 h-4 w-4" aria-hidden="true" />
                {t("requestFlow.saveDraftBtn")}
              </Button>
              <Button
                type="button"
                disabled={submitting}
                onClick={() => void handleFinalAction(false)}
                className="min-h-[48px]"
              >
                <Send className="mr-1.5 h-4 w-4" aria-hidden="true" />
                {submitting ? "Sending..." : t("requestFlow.submitBtn")}
              </Button>
            </div>
          </section>
        ) : null}
      </div>
    </FarmerShell>
  );
}
