"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import { Bot, CheckCircle2, Send } from "lucide-react";
import { apiClient, type AssistantChatResponse } from "@/lib/api/client";

interface AdminTurn {
  id: string;
  query: string;
  resp: AssistantChatResponse;
}

export function AdminAssistantPanel() {
  const t = useTranslations("assistantUi");
  const [locale, setLocale] = React.useState<"en" | "te" | "hi" | "ta">("en");
  const [question, setQuestion] = React.useState("");
  const [loading, setLoading] = React.useState(false);
  const [turns, setTurns] = React.useState<AdminTurn[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const seqRef = React.useRef(0);

  async function askOfficial(qText: string) {
    const clean = qText.trim();
    if (!clean || loading) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.assistantChat({
        text: clean,
        session_id: "official-cmd",
        preferred_locale: locale,
        low_bandwidth: true,
        speech_speed: 1.0,
        stream: false,
      });
      seqRef.current += 1;
      const id = `admin-turn-${seqRef.current}`;
      setTurns((prev) => [...prev.slice(-7), { id, query: clean, resp: res }]);
      setQuestion("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Assistant request failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-3 p-3 text-xs" data-testid="admin-assistant-panel">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#FFB454]/30 bg-[#FFB454]/10 px-3 py-2">
        <div className="flex items-center gap-1.5 text-[#ECF6FA]">
          <Bot className="h-4 w-4 text-[#2DE2E6]" />
          <span className="font-medium">{t("officialTitle")}</span>
        </div>
        <select
          aria-label="Official Assistant Language"
          value={locale}
          onChange={(e) => setLocale(e.target.value as typeof locale)}
          className="rounded border border-[#8FD6E8]/25 bg-[#04121F] px-2 py-0.5 text-[11px] text-[#ECF6FA]"
        >
          <option value="en">English</option>
          <option value="te">తెలుగు</option>
          <option value="hi">हिंदी</option>
          <option value="ta">தமிழ்</option>
        </select>
      </div>

      <p className="text-[11px] text-[#9BB4C7]">{t("disclaimer")}</p>

      <div className="flex flex-wrap gap-1.5">
        {[
          "How many requests are pending approval?",
          "Summarize reservoir storage in my scope",
          "Summarize district groundwater status",
          "How is soil moisture in my district?",
          "What is IoT sensor health status?",
          "Explain latest optimization plan metrics",
        ].map((preset) => (
          <button
            key={preset}
            type="button"
            disabled={loading}
            onClick={() => void askOfficial(preset)}
            className="rounded-full border border-[#8FD6E8]/20 bg-[#04121F] px-2.5 py-1 text-[11px] text-[#ECF6FA] hover:border-[#2DE2E6]"
          >
            {preset}
          </button>
        ))}
      </div>

      {turns.length > 0 ? (
        <div className="max-h-56 space-y-2 overflow-y-auto pr-1">
          {turns.map((turn, idx) => {
            const isLatest = idx === turns.length - 1;
            return (
              <div key={turn.id} className="space-y-1.5 rounded-xl border border-[#2DE2E6]/35 bg-[#04121F]/90 p-3">
                <p className="text-[11px] font-medium text-[#2DE2E6]">You: {turn.query}</p>
                <p className="text-sm leading-relaxed text-[#ECF6FA]">{turn.resp.reply_text}</p>
                <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-[#9BB4C7]">
                  <span>
                    {t("sourcePrefix")}: <strong className="text-[#7FF3F6]">{turn.resp.source_citation}</strong>
                  </span>
                  {isLatest ? (
                    <span className="inline-flex items-center gap-1 text-[#7BD389]">
                      <CheckCircle2 className="h-3 w-3" /> {turn.resp.grounding_passed ? "Grounded" : "Blocked"} ·{" "}
                      {turn.resp.status_badge}
                    </span>
                  ) : null}
                </div>
              </div>
            );
          })}
        </div>
      ) : null}

      {error ? <p className="text-[#FF6B6B]">{error}</p> : null}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          void askOfficial(question);
        }}
        className="flex items-center gap-2"
      >
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask about queue counts, reservoirs, groundwater, or allocation metrics…"
          className="min-w-0 flex-1 rounded-lg border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA] focus:border-[#2DE2E6] focus:outline-none"
        />
        <button
          type="submit"
          disabled={loading || !question.trim()}
          className="inline-flex items-center gap-1 rounded-lg bg-[#2DE2E6] px-3 py-2 font-medium text-[#04121F] disabled:opacity-50"
        >
          <Send className="h-3.5 w-3.5" /> Ask
        </button>
      </form>
    </div>
  );
}
