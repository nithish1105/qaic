"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { Download, Shield, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FarmerShell } from "@/components/portal/FarmerShell";
import { ApiError, apiClient, type AuthUserSummary } from "@/lib/api";

export function FarmerPrivacyView() {
  const t = useTranslations("farmerPortal");
  const router = useRouter();
  const [user, setUser] = React.useState<AuthUserSummary | null>(null);
  const [crops, setCrops] = React.useState("");
  const [soilType, setSoilType] = React.useState("");
  const [delReason, setDelReason] = React.useState("");
  const [msg, setMsg] = React.useState<string | null>(null);

  React.useEffect(() => {
    let active = true;
    async function load() {
      try {
        const me = await apiClient.getMe();
        if (!active) return;
        if (me.role !== "farmer") {
          router.replace("/admin");
          return;
        }
        setUser(me);
        const fp = me.farm_profile as { crops?: string[]; soil_type?: string } | undefined;
        if (fp?.crops) setCrops(fp.crops.join(", "));
        if (fp?.soil_type) setSoilType(fp.soil_type);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.replace("/login?next=/farmer/privacy");
        }
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [router]);

  async function handleExportJson() {
    const data = await apiClient.exportFarmerData();
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `qwater-ap-my-data-${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    setMsg("Downloaded your personal data export.");
  }

  return (
    <FarmerShell user={user}>
      <div className="space-y-4">
        <h1 className="font-display text-2xl font-semibold text-[#ECF6FA]">{t("privacy.title")}</h1>
        {msg ? (
          <div role="status" className="rounded-xl border border-[#7BD389]/45 bg-[#7BD389]/15 p-3 text-sm text-[#9FE4AA]">
            {msg}
          </div>
        ) : null}

        {/* Plain Language Privacy Charter */}
        <section className="q-farmer-card space-y-2.5 rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4 text-xs leading-relaxed text-[#B7CEDA]">
          <div className="flex items-center gap-2 text-sm font-semibold text-[#2DE2E6]">
            <Shield className="h-4 w-4" aria-hidden="true" />
            <span>Your Data & Privacy</span>
          </div>
          <p>{t("privacy.whatWeCollect")}</p>
          <p>{t("privacy.whoCanSee")}</p>
        </section>

        {/* Optional Farm Profile */}
        <section className="q-farmer-card space-y-3 rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4 text-xs">
          <h2 className="text-sm font-semibold text-[#ECF6FA]">Optional Farm Profile</h2>
          <div>
            <label htmlFor="fp-crops" className="block text-[#9BB4C7]">Crops (comma-separated)</label>
            <input
              id="fp-crops"
              type="text"
              value={crops}
              onChange={(e) => setCrops(e.target.value)}
              className="mt-1 min-h-[44px] w-full rounded-xl border border-[#8FD6E8]/25 bg-[#04121F] px-3 text-sm text-[#ECF6FA]"
            />
          </div>
          <div>
            <label htmlFor="fp-soil" className="block text-[#9BB4C7]">Primary soil type</label>
            <input
              id="fp-soil"
              type="text"
              value={soilType}
              onChange={(e) => setSoilType(e.target.value)}
              className="mt-1 min-h-[44px] w-full rounded-xl border border-[#8FD6E8]/25 bg-[#04121F] px-3 text-sm text-[#ECF6FA]"
            />
          </div>
          <Button
            type="button"
            onClick={async () => {
              const updated = await apiClient.updateFarmerProfile({
                farm_profile: {
                  crops: crops.split(",").map((s) => s.trim()).filter(Boolean),
                  soil_type: soilType.trim() || undefined,
                },
                accept_privacy_notice: true,
              });
              setUser(updated);
              setMsg("Saved farm profile.");
            }}
            className="min-h-[46px] w-full"
          >
            {t("privacy.savePrefsBtn")}
          </Button>
        </section>

        {/* Download & Deletion Request */}
        <section className="q-farmer-card space-y-3 rounded-2xl border border-[#8FD6E8]/20 bg-[#071A2C] p-4 text-xs">
          <Button type="button" variant="outline" onClick={() => void handleExportJson()} className="min-h-[48px] w-full">
            <Download className="mr-2 h-4 w-4" aria-hidden="true" />
            {t("privacy.downloadBtn")}
          </Button>

          <div className="border-t border-[#8FD6E8]/15 pt-3">
            <label htmlFor="del-reason" className="block font-semibold text-[#FFB454]">
              {t("privacy.deleteTitle")}
            </label>
            <input
              id="del-reason"
              type="text"
              value={delReason}
              onChange={(e) => setDelReason(e.target.value)}
              placeholder="Optional reason..."
              className="mt-1.5 min-h-[44px] w-full rounded-xl border border-[#FFB454]/35 bg-[#04121F] px-3 text-sm text-[#ECF6FA]"
            />
            <Button
              type="button"
              variant="outline"
              onClick={async () => {
                const res = await apiClient.requestFarmerDeletion(delReason || "Requested via Farmer Portal");
                setMsg(res.detail);
              }}
              className="mt-2 min-h-[46px] w-full border-[#FFB454]/45 text-[#FFB454]"
            >
              <Trash2 className="mr-2 h-4 w-4" aria-hidden="true" />
              {t("privacy.deleteBtn")}
            </Button>
          </div>
        </section>
      </div>
    </FarmerShell>
  );
}
