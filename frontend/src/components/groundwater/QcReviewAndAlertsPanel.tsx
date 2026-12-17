"use client";

import * as React from "react";
import { Download, BellRing, Check, X, MessageSquare } from "lucide-react";
import { apiClient, type IoTDeadLetterItem, type IoTQcReadingItem } from "@/lib/api/client";

interface Props {
  canReviewQc: boolean;
  onChanged: () => void;
}

export function QcReviewAndAlertsPanel({ canReviewQc, onChanged }: Props) {
  const [filter, setFilter] = React.useState<"suspect" | "bad" | "all">("all");
  const [queue, setQueue] = React.useState<IoTQcReadingItem[]>([]);
  const [dlq, setDlq] = React.useState<IoTDeadLetterItem[]>([]);
  const [notesById, setNotesById] = React.useState<Record<string, string>>({});
  const [alertSummary, setAlertSummary] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(false);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    try {
      const [qRows, dRows] = await Promise.all([apiClient.listQcQueue(filter), apiClient.listDeadLetters(25)]);
      setQueue(qRows);
      setDlq(dRows);
    } finally {
      setLoading(false);
    }
  }, [filter]);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleReview(readingId: string, action: "accept" | "reject" | "annotate") {
    const notes = notesById[readingId]?.trim() || `Officer ${action}ed reading after telemetry inspection`;
    await apiClient.reviewQcReading(readingId, { action, notes });
    await loadData();
    onChanged();
  }

  async function handleEvaluateAlerts() {
    const res = await apiClient.evaluateAlertRules();
    setAlertSummary(
      res.alerts_triggered.length > 0
        ? `Triggered ${res.alerts_triggered.length} alert(s): ${res.alerts_triggered.map((a) => a.code).join(", ")}`
        : `Evaluated ${res.evaluated_rules} rule(s); no new alerts triggered.`
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/80 p-3.5">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleEvaluateAlerts}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#FFB454]/45 bg-[#FFB454]/15 px-3 py-1.5 text-xs font-medium text-[#FFB454] hover:bg-[#FFB454]/25"
          >
            <BellRing className="h-3.5 w-3.5" /> Evaluate IoT Alert Rules
          </button>
          <button
            type="button"
            onClick={() => void apiClient.downloadBinary(apiClient.exportIotUrl("csv"), "qwater-iot-telemetry.csv")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#2DE2E6]/40 bg-[#2DE2E6]/10 px-3 py-1.5 text-xs font-medium text-[#2DE2E6] hover:bg-[#2DE2E6]/20"
          >
            <Download className="h-3.5 w-3.5" /> Export CSV
          </button>
          <button
            type="button"
            onClick={() => void apiClient.downloadBinary(apiClient.exportIotUrl("xlsx"), "qwater-iot-telemetry.xlsx")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#7BD389]/40 bg-[#7BD389]/10 px-3 py-1.5 text-xs font-medium text-[#7BD389] hover:bg-[#7BD389]/20"
          >
            <Download className="h-3.5 w-3.5" /> Export XLSX
          </button>
        </div>

        <select
          aria-label="Filter QC queue"
          value={filter}
          onChange={(e) => setFilter(e.target.value as typeof filter)}
          className="rounded-lg border border-[#8FD6E8]/20 bg-[#04121F] px-2.5 py-1.5 text-xs text-[#ECF6FA]"
        >
          <option value="all">Suspect + Bad + Calibrating</option>
          <option value="suspect">Suspect Only</option>
          <option value="bad">Bad Only</option>
        </select>
      </div>

      {alertSummary ? (
        <div className="rounded-lg border border-[#2DE2E6]/35 bg-[#2DE2E6]/10 px-3.5 py-2 text-xs text-[#ECF6FA]">
          {alertSummary}
        </div>
      ) : null}

      <div className="rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/80 p-3.5">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="font-display text-base text-[#ECF6FA]">QC Review Queue ({queue.length})</h3>
          {loading ? <span className="text-xs text-[#9BB4C7]">Refreshing…</span> : null}
        </div>
        {queue.length === 0 ? (
          <p className="text-xs text-[#9BB4C7]">No flagged readings in queue.</p>
        ) : (
          <div className="space-y-2">
            {queue.slice(0, 20).map((r) => (
              <div key={r.id} className="rounded-lg border border-[#8FD6E8]/12 bg-[#04121F]/70 p-2.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <strong className="text-[#ECF6FA]">{r.sensor_id}</strong> · {r.metric_type} ·{" "}
                    <span className="font-mono-tech text-[#2DE2E6]">
                      raw={r.raw_value ?? r.metric_value} → corr={r.corrected_value ?? r.metric_value} {r.unit}
                    </span>
                  </div>
                  <span
                    className={`rounded px-2 py-0.5 font-mono-tech text-[10px] uppercase ${
                      r.quality === "suspect" ? "bg-[#FFB454]/20 text-[#FFB454]" : "bg-[#FF6B6B]/20 text-[#FF6B6B]"
                    }`}
                  >
                    {r.quality} · {r.review_status}
                  </span>
                </div>
                <div className="mt-1 text-[11px] text-[#9BB4C7]">
                  Reason: {r.quality_reason || "Flagged by calibration/QC pipeline"} · {r.observed_at.slice(0, 16)}
                </div>
                {canReviewQc ? (
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <input
                      value={notesById[r.id] || ""}
                      onChange={(e) => setNotesById((prev) => ({ ...prev, [r.id]: e.target.value }))}
                      placeholder="Audit review rationale…"
                      className="min-w-[200px] flex-1 rounded border border-[#8FD6E8]/20 bg-[#071A2C] px-2 py-1 text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => void handleReview(r.id, "accept")}
                      className="inline-flex items-center gap-1 rounded bg-[#7BD389]/20 px-2.5 py-1 text-[#7BD389] hover:bg-[#7BD389]/30"
                    >
                      <Check className="h-3 w-3" /> Accept
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleReview(r.id, "reject")}
                      className="inline-flex items-center gap-1 rounded bg-[#FF6B6B]/20 px-2.5 py-1 text-[#FF6B6B] hover:bg-[#FF6B6B]/30"
                    >
                      <X className="h-3 w-3" /> Reject
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleReview(r.id, "annotate")}
                      className="inline-flex items-center gap-1 rounded bg-[#2DE2E6]/15 px-2.5 py-1 text-[#2DE2E6] hover:bg-[#2DE2E6]/25"
                    >
                      <MessageSquare className="h-3 w-3" /> Annotate
                    </button>
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="rounded-xl border border-[#8FD6E8]/20 bg-[#071A2C]/80 p-3.5">
        <h3 className="mb-2 font-display text-base text-[#ECF6FA]">Dead-Letter Telemetry Log ({dlq.length})</h3>
        {dlq.length === 0 ? (
          <p className="text-xs text-[#9BB4C7]">Zero rejected/malformed payloads logged.</p>
        ) : (
          <div className="max-h-48 space-y-1.5 overflow-y-auto text-xs">
            {dlq.map((d) => (
              <div key={d.id} className="flex items-center justify-between rounded border border-[#FF6B6B]/20 bg-[#04121F]/70 px-2.5 py-1.5">
                <span>
                  <strong className="text-[#FF6B6B]">{d.error_code}</strong> ({d.device_code || "unknown"}) — {d.error_detail}
                </span>
                <span className="font-mono-tech text-[10px] text-[#9BB4C7]">{d.received_at.slice(0, 16)}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
