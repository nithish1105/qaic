"use client";

import * as React from "react";
import { X, Wrench, ShieldAlert, CheckCircle2, Sliders } from "lucide-react";
import { apiClient, type IoTDeviceDetailResponse } from "@/lib/api/client";

interface Props {
  deviceId: string | null;
  canWrite: boolean;
  onClose: () => void;
  onChanged: () => void;
}

export function DeviceDetailDrawer({ deviceId, canWrite, onClose, onChanged }: Props) {
  const [detail, setDetail] = React.useState<IoTDeviceDetailResponse | null>(null);
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [notice, setNotice] = React.useState<string | null>(null);

  // Calibration form state
  const [calMetric, setCalMetric] = React.useState("depth_to_water_m");
  const [calSlope, setCalSlope] = React.useState("1.0");
  const [calOffset, setCalOffset] = React.useState("0.0");
  const [calRef, setCalRef] = React.useState("Field dip-meter check #2");

  // Status update form state
  const [nextStatus, setNextStatus] = React.useState<"active" | "maintenance" | "faulty" | "revoked" | "silent">("maintenance");
  const [maintSummary, setMaintSummary] = React.useState("Routine transducer dip check");

  React.useEffect(() => {
    if (!deviceId) {
      setDetail(null);
      return;
    }
    let active = true;
    setLoading(true);
    setError(null);
    setNotice(null);
    apiClient
      .getDevice(deviceId)
      .then((res) => {
        if (!active) return;
        setDetail(res);
        if (res.recent_readings[0]?.metric_type) {
          setCalMetric(res.recent_readings[0].metric_type);
        }
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to load device details");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [deviceId]);

  if (!deviceId) return null;

  async function handleAddCalibration(e: React.FormEvent) {
    e.preventDefault();
    if (!detail) return;
    setError(null);
    try {
      await apiClient.addCalibration(detail.device.id, {
        metric_type: calMetric,
        slope: Number(calSlope),
        offset: Number(calOffset),
        source_reference: calRef,
      });
      setNotice("Saved calibration curve (raw values remain preserved).");
      const fresh = await apiClient.getDevice(detail.device.id);
      setDetail(fresh);
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Calibration update failed");
    }
  }

  async function handleStatusUpdate(e: React.FormEvent) {
    e.preventDefault();
    if (!detail) return;
    setError(null);
    try {
      await apiClient.updateDeviceStatus(detail.device.id, {
        status: nextStatus,
        summary: maintSummary,
      });
      setNotice(`Updated device status to '${nextStatus}' cleanly with audit log.`);
      const fresh = await apiClient.getDevice(detail.device.id);
      setDetail(fresh);
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Device status update failed");
    }
  }

  return (
    <div
      className="fixed inset-y-0 right-0 z-50 w-full max-w-xl overflow-y-auto border-l border-[#8FD6E8]/25 bg-[#04121F]/96 p-5 text-[#ECF6FA] shadow-2xl backdrop-blur-xl"
      role="dialog"
      aria-label="IoT Device Details Drawer"
    >
      <div className="flex items-start justify-between gap-3 border-b border-[#8FD6E8]/15 pb-3">
        <div>
          <span className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#2DE2E6]">
            {detail?.device.device_type_code || "SENSOR DEVICE"}
          </span>
          <h2 className="font-display text-xl text-[#ECF6FA]">
            {detail ? `${detail.device.name} (${detail.device.device_code})` : "Loading device…"}
          </h2>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close device drawer"
          className="rounded-lg border border-[#8FD6E8]/20 p-1.5 text-[#9BB4C7] hover:text-[#ECF6FA]"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {loading ? <p className="mt-4 text-xs text-[#9BB4C7]">Loading telemetry & logs…</p> : null}
      {error ? <p className="mt-3 rounded border border-[#FF6B6B]/40 bg-[#FF6B6B]/10 p-2.5 text-xs text-[#FF6B6B]">{error}</p> : null}
      {notice ? <p className="mt-3 rounded border border-[#7BD389]/40 bg-[#7BD389]/10 p-2.5 text-xs text-[#7BD389]">{notice}</p> : null}

      {detail ? (
        <div className="mt-4 space-y-5 text-xs">
          <div className="grid grid-cols-2 gap-2.5 rounded-xl border border-[#8FD6E8]/15 bg-[#071A2C]/80 p-3 sm:grid-cols-4">
            <div>
              <div className="text-[#9BB4C7]">Status</div>
              <div className="mt-0.5 font-mono-tech font-semibold uppercase text-[#2DE2E6]">{detail.device.status}</div>
            </div>
            <div>
              <div className="text-[#9BB4C7]">Battery / Signal</div>
              <div className="mt-0.5 font-mono-tech">
                {detail.device.battery_pct ?? "—"}% / {detail.device.signal_dbm ?? "—"} dBm
              </div>
            </div>
            <div>
              <div className="text-[#9BB4C7]">Uptime</div>
              <div className="mt-0.5 font-mono-tech">{detail.device.uptime_pct}%</div>
            </div>
            <div>
              <div className="text-[#9BB4C7]">Provenance</div>
              <div className="mt-0.5 font-mono-tech text-[#FFB454]">
                {detail.device.is_demo ? "Demo data" : "Field verified"}
              </div>
            </div>
          </div>

          <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#071A2C]/60 p-3">
            <div className="font-medium text-[#ECF6FA]">Hardware Compatibility & Topic ACL</div>
            <p className="mt-1 text-[#9BB4C7]">{detail.device.hardware_class_note}</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {detail.device.allowed_topics.map((tp) => (
                <code key={tp} className="rounded bg-[#04121F] px-2 py-0.5 text-[10px] text-[#7FF3F6]">
                  {tp}
                </code>
              ))}
            </div>
          </div>

          {canWrite ? (
            <div className="grid gap-3 md:grid-cols-2">
              <form onSubmit={handleAddCalibration} className="space-y-2 rounded-xl border border-[#8FD6E8]/15 bg-[#071A2C]/60 p-3">
                <div className="flex items-center gap-1.5 font-medium text-[#2DE2E6]">
                  <Sliders className="h-3.5 w-3.5" /> Apply Calibration Curve
                </div>
                <input
                  value={calMetric}
                  onChange={(e) => setCalMetric(e.target.value)}
                  className="w-full rounded border border-[#8FD6E8]/20 bg-[#04121F] px-2 py-1 text-xs"
                  placeholder="metric_type"
                />
                <div className="grid grid-cols-2 gap-2">
                  <input
                    value={calSlope}
                    onChange={(e) => setCalSlope(e.target.value)}
                    type="number"
                    step="0.001"
                    className="rounded border border-[#8FD6E8]/20 bg-[#04121F] px-2 py-1 text-xs"
                    placeholder="Slope"
                  />
                  <input
                    value={calOffset}
                    onChange={(e) => setCalOffset(e.target.value)}
                    type="number"
                    step="0.01"
                    className="rounded border border-[#8FD6E8]/20 bg-[#04121F] px-2 py-1 text-xs"
                    placeholder="Offset"
                  />
                </div>
                <input
                  value={calRef}
                  onChange={(e) => setCalRef(e.target.value)}
                  className="w-full rounded border border-[#8FD6E8]/20 bg-[#04121F] px-2 py-1 text-xs"
                  placeholder="Field calibration reference"
                />
                <button
                  type="submit"
                  className="w-full rounded bg-[#2DE2E6]/20 px-3 py-1.5 font-medium text-[#2DE2E6] hover:bg-[#2DE2E6]/30"
                >
                  Save Calibration
                </button>
              </form>

              <form onSubmit={handleStatusUpdate} className="space-y-2 rounded-xl border border-[#8FD6E8]/15 bg-[#071A2C]/60 p-3">
                <div className="flex items-center gap-1.5 font-medium text-[#FFB454]">
                  <Wrench className="h-3.5 w-3.5" /> Lifecycle / Revoke Control
                </div>
                <select
                  value={nextStatus}
                  onChange={(e) => setNextStatus(e.target.value as typeof nextStatus)}
                  className="w-full rounded border border-[#8FD6E8]/20 bg-[#04121F] px-2 py-1 text-xs"
                >
                  <option value="active">Active (Normal)</option>
                  <option value="maintenance">Maintenance (Flag readings calibrating)</option>
                  <option value="faulty">Faulty (Exclude from analytics)</option>
                  <option value="revoked">Revoked (Block telemetry credentials)</option>
                </select>
                <input
                  value={maintSummary}
                  onChange={(e) => setMaintSummary(e.target.value)}
                  className="w-full rounded border border-[#8FD6E8]/20 bg-[#04121F] px-2 py-1 text-xs"
                  placeholder="Audit summary"
                />
                <button
                  type="submit"
                  className="w-full rounded border border-[#FFB454]/40 bg-[#FFB454]/15 px-3 py-1.5 font-medium text-[#FFB454] hover:bg-[#FFB454]/25"
                >
                  Update & Audit Status
                </button>
              </form>
            </div>
          ) : (
            <div className="rounded border border-[#8FD6E8]/15 bg-[#071A2C]/40 p-2.5 text-[#9BB4C7]">
              Read-only view (`water_admin` or `super_admin` required for calibration/revocation).
            </div>
          )}

          <div>
            <div className="mb-1.5 font-medium text-[#ECF6FA]">Recent Telemetry (Raw vs Corrected & QC)</div>
            <div className="max-h-60 overflow-y-auto rounded-xl border border-[#8FD6E8]/15">
              <table className="w-full text-left text-[11px]">
                <thead className="sticky top-0 bg-[#071A2C] text-[#9BB4C7]">
                  <tr>
                    <th className="px-2 py-1.5">Time (UTC)</th>
                    <th className="px-2 py-1.5">Metric</th>
                    <th className="px-2 py-1.5">Raw → Corrected</th>
                    <th className="px-2 py-1.5">QC</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#8FD6E8]/10">
                  {detail.recent_readings.slice(0, 20).map((r) => (
                    <tr key={r.id}>
                      <td className="px-2 py-1 font-mono-tech text-[#9BB4C7]">{r.observed_at.slice(0, 16)}</td>
                      <td className="px-2 py-1">{r.metric_type}</td>
                      <td className="px-2 py-1 font-mono-tech">
                        {r.raw_value ?? r.metric_value} → {r.corrected_value ?? r.metric_value} {r.unit}
                      </td>
                      <td className="px-2 py-1">
                        <span
                          className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] ${
                            r.quality === "good"
                              ? "bg-[#7BD389]/15 text-[#7BD389]"
                              : r.quality === "suspect"
                              ? "bg-[#FFB454]/15 text-[#FFB454]"
                              : "bg-[#FF6B6B]/15 text-[#FF6B6B]"
                          }`}
                        >
                          {r.quality === "good" ? <CheckCircle2 className="h-3 w-3" /> : <ShieldAlert className="h-3 w-3" />}
                          {r.quality}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
