"use client";

import * as React from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import {
  Bot,
  CheckCircle2,
  ExternalLink,
  Gauge,
  Mic,
  MicOff,
  Pause,
  Play,
  Send,
  ThumbsDown,
  ThumbsUp,
  AlertTriangle,
  Wifi,
  X,
} from "lucide-react";
import { apiClient, type AssistantChatResponse } from "@/lib/api/client";

interface TurnItem {
  id: string;
  query: string;
  resp: AssistantChatResponse;
}

interface SpeechRecAlternative {
  transcript: string;
}

interface SpeechRecResultItem {
  isFinal?: boolean;
  length: number;
  [index: number]: SpeechRecAlternative;
}

interface SpeechRecLike {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  continuous: boolean;
  onresult: ((ev: { results: ArrayLike<SpeechRecResultItem> }) => void) | null;
  onerror: ((ev: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

function bcp47ForLocale(loc: string): string {
  if (loc === "te") return "te-IN";
  if (loc === "hi") return "hi-IN";
  if (loc === "ta") return "ta-IN";
  return "en-IN";
}

export function FarmerVoiceAssistant() {
  const t = useTranslations("assistantUi");
  const activeLocale = (useLocale() || "en") as "en" | "te" | "hi" | "ta";

  const [open, setOpen] = React.useState(false);
  const [sessionId] = React.useState(() => `f-${Math.random().toString(36).slice(2, 10)}`);
  const [inputText, setInputText] = React.useState("");
  const [sending, setSending] = React.useState(false);
  const [listening, setListening] = React.useState(false);
  const [handsFree, setHandsFree] = React.useState(false);
  const [lowBandwidth, setLowBandwidth] = React.useState(false);
  const [speed, setSpeed] = React.useState<0.85 | 1.0 | 1.25>(1.0);
  const [speaking, setSpeaking] = React.useState(false);
  const [turns, setTurns] = React.useState<TurnItem[]>([]);
  const [interimText, setInterimText] = React.useState("");
  const [feedbackSent, setFeedbackSent] = React.useState<Record<string, string>>({});
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  const recognitionRef = React.useRef<SpeechRecLike | null>(null);

  React.useEffect(() => {
    const onOpen = () => setOpen(true);
    window.addEventListener("qwater:open-farmer-assistant", onOpen);
    return () => {
      window.removeEventListener("qwater:open-farmer-assistant", onOpen);
      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore cleanup stop errors
      }
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  const speakText = React.useCallback(
    (text: string, langTag: string) => {
      if (lowBandwidth || typeof window === "undefined" || !("speechSynthesis" in window)) return;
      try {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(text);
        utter.lang = langTag;
        utter.rate = speed;
        utter.onstart = () => setSpeaking(true);
        utter.onend = () => setSpeaking(false);
        utter.onerror = () => setSpeaking(false);
        window.speechSynthesis.speak(utter);
      } catch {
        setSpeaking(false);
      }
    },
    [lowBandwidth, speed]
  );

  const stopSpeech = React.useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeaking(false);
  }, []);

  const submitQuery = React.useCallback(
    async (textVal: string, viaVoice = false) => {
      const clean = textVal.trim();
      if (!clean || sending) return;
      setSending(true);
      setErrorMsg(null);
      try {
        const resp = viaVoice
          ? await apiClient.assistantVoice({
              transcript_hint: clean,
              locale: activeLocale,
              session_id: sessionId,
              low_bandwidth: lowBandwidth,
              speed,
              retain_audio_consent: false,
            })
          : await apiClient.assistantChat({
              text: clean,
              session_id: sessionId,
              preferred_locale: activeLocale,
              low_bandwidth: lowBandwidth,
              speech_speed: speed,
              stream: false,
            });
        const id = `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
        setTurns((prev) => [...prev.slice(-7), { id, query: clean, resp }]);
        setInputText("");
        speakText(resp.reply_text, resp.bcp47_lang || bcp47ForLocale(activeLocale));
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Could not reach assistant right now.");
      } finally {
        setSending(false);
      }
    },
    [activeLocale, lowBandwidth, sending, sessionId, speakText, speed]
  );

  const toggleMic = React.useCallback(() => {
    if (listening && recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // ignore stop errors
      }
      setListening(false);
      setInterimText("");
      return;
    }
    if (typeof window === "undefined") return;
    const w = window as unknown as {
      SpeechRecognition?: new () => SpeechRecLike;
      webkitSpeechRecognition?: new () => SpeechRecLike;
    };
    const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!Ctor) {
      setErrorMsg(t("micUnavailable"));
      return;
    }
    setErrorMsg(null);
    setInterimText("");
    const rec = new Ctor();
    rec.lang = bcp47ForLocale(activeLocale);
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    rec.continuous = handsFree;

    let latestTranscript = "";
    let submittedFinal = false;

    rec.onresult = (ev) => {
      let combined = "";
      let hasFinal = false;
      for (let i = 0; i < ev.results.length; i += 1) {
        const resItem = ev.results[i];
        const part = resItem?.[0]?.transcript || "";
        combined += part;
        if (resItem?.isFinal) hasFinal = true;
      }
      const clean = combined.trim();
      latestTranscript = clean;
      setInterimText(clean);
      if (hasFinal && clean && !submittedFinal) {
        submittedFinal = true;
        setInterimText("");
        void submitQuery(clean, true);
      }
    };
    rec.onerror = (ev) => {
      const code = ev?.error || "";
      setListening(false);
      setInterimText("");
      if (code === "no-speech") {
        setErrorMsg(t("micNoSpeech"));
      } else if (code === "not-allowed" || code === "service-not-allowed" || code === "audio-capture") {
        setErrorMsg(t("micPermissionDenied"));
      } else if (code !== "aborted") {
        setErrorMsg(t("micUnavailable"));
      }
    };
    rec.onend = () => {
      setListening(false);
      setInterimText("");
      if (latestTranscript && !submittedFinal) {
        submittedFinal = true;
        void submitQuery(latestTranscript, true);
      }
    };

    recognitionRef.current = rec;
    try {
      rec.start();
      setListening(true);
    } catch {
      setListening(false);
      setErrorMsg(t("micPermissionDenied"));
    }
  }, [activeLocale, handsFree, listening, submitQuery, t]);

  async function sendFeedback(turn: TurnItem, rating: "helpful" | "not_helpful" | "wrong") {
    try {
      await apiClient.submitAssistantFeedback({
        session_id: sessionId,
        locale: activeLocale,
        intent: turn.resp.intent,
        rating,
      });
      setFeedbackSent((prev) => ({ ...prev, [turn.id]: rating }));
    } catch {
      // ignore benign offline rating errors
    }
  }

  const latest = turns[turns.length - 1];

  return (
    <>
      {/* Floating Microphone FAB with calm ocean ripple */}
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-label={t("farmerTitle")}
        data-testid="farmer-assistant-fab"
        className="fixed right-4 bottom-20 z-50 flex h-14 w-14 items-center justify-center rounded-full border border-[#2DE2E6]/65 bg-[#071A2C] text-[#2DE2E6] shadow-[0_8px_32px_rgba(45,226,230,0.32)] transition hover:scale-105 md:bottom-6"
      >
        {listening ? <span className="absolute inset-0 animate-ping rounded-full bg-[#2DE2E6]/35" /> : null}
        {open ? <X className="h-6 w-6" /> : <Mic className="h-6 w-6" />}
      </button>

      {open ? (
        <aside
          aria-label={t("farmerTitle")}
          data-testid="farmer-assistant-drawer"
          className="fixed right-3 bottom-36 z-50 flex max-h-[68dvh] w-[calc(100vw-24px)] max-w-[390px] flex-col overflow-hidden rounded-2xl border border-[#2DE2E6]/40 bg-[#04121F]/97 text-[#ECF6FA] shadow-2xl backdrop-blur-xl md:bottom-22 md:max-h-[76dvh]"
        >
          {/* Header + Controls */}
          <div className="border-b border-[#8FD6E8]/15 bg-[#071A2C]/90 px-3.5 py-2.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Bot className="h-4 w-4 text-[#2DE2E6]" />
                <span className="font-display text-sm font-semibold">{t("farmerTitle")}</span>
              </div>
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close voice assistant"
                className="rounded p-1 text-[#9BB4C7] hover:text-[#ECF6FA]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-1 text-[10px] text-[#FFB454]">{t("disclaimer")}</p>

            {/* Voice speed & low-bandwidth bar */}
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#9BB4C7]">
              <label className="inline-flex items-center gap-1 cursor-pointer">
                <input
                  type="checkbox"
                  checked={handsFree}
                  onChange={(e) => setHandsFree(e.target.checked)}
                  className="accent-[#2DE2E6]"
                />
                <span>{t("handsFree")}</span>
              </label>

              <label className="inline-flex items-center gap-1 cursor-pointer">
                <input
                  type="checkbox"
                  checked={lowBandwidth}
                  onChange={(e) => setLowBandwidth(e.target.checked)}
                  className="accent-[#7BD389]"
                />
                <Wifi className="h-3 w-3" />
                <span>{t("lowBandwidth")}</span>
              </label>

              <div className="inline-flex items-center gap-1">
                <Gauge className="h-3 w-3" />
                {([0.85, 1.0, 1.25] as const).map((sp) => (
                  <button
                    key={sp}
                    type="button"
                    onClick={() => setSpeed(sp)}
                    className={`rounded px-1.5 py-0.5 font-mono-tech text-[10px] ${
                      speed === sp ? "bg-[#2DE2E6]/20 text-[#2DE2E6]" : "text-[#9BB4C7]"
                    }`}
                  >
                    {sp}x
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Captions & Transcript Feed */}
          <div className="flex-1 space-y-2.5 overflow-y-auto p-3 text-sm">
            {listening ? (
              <div
                role="status"
                className="flex items-center gap-2 rounded-xl border border-[#2DE2E6]/50 bg-[#2DE2E6]/10 px-3 py-2 text-xs text-[#7FF3F6]"
              >
                <span className="h-2.5 w-2.5 animate-ping rounded-full bg-[#2DE2E6]" />
                <span>{interimText ? `“${interimText}”` : t("listeningPrompt")}</span>
              </div>
            ) : null}
            {turns.length === 0 ? (
              <div className="space-y-2 text-xs text-[#9BB4C7]">
                <p>Tap a quick button below or tap the microphone to ask in Telugu, Hindi, Tamil, or English:</p>
              </div>
            ) : (
              turns.map((turn) => {
                const pre = turn.resp.guided_prefill;
                const prefillUrl = pre
                  ? `/farmer/request?prefill=1&reason=${encodeURIComponent(String(pre.reason || "crop_stage_critical"))}&crop=${encodeURIComponent(String(pre.crop_name || "Paddy"))}&acres=${encodeURIComponent(String(pre.acres || 4))}`
                  : null;
                return (
                  <div key={turn.id} className="space-y-1.5 rounded-xl border border-[#8FD6E8]/15 bg-[#071A2C]/80 p-2.5">
                    <div className="text-xs font-medium text-[#2DE2E6]">You: {turn.query}</div>
                    <p
                      className="text-base leading-relaxed text-[#ECF6FA]"
                      aria-live="polite"
                    >
                      {turn.resp.reply_text}
                    </p>
                    <div className="flex flex-wrap items-center justify-between gap-1.5 pt-1 text-[10px] text-[#9BB4C7]">
                      <span>
                        {t("sourcePrefix")}: <strong className="text-[#7FF3F6]">{turn.resp.source_citation}</strong>
                        {turn.resp.is_demo ? " · Demo data" : ""}
                        {turn.resp.is_estimated ? " · Estimated" : ""}
                      </span>
                      <span className="inline-flex items-center gap-1 text-[#7BD389]">
                        <CheckCircle2 className="h-3 w-3" />
                        {turn.resp.grounding_passed ? "Grounded" : "Blocked"}
                      </span>
                    </div>

                    {prefillUrl ? (
                      <Link
                        href={prefillUrl}
                        onClick={() => setOpen(false)}
                        className="mt-1 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-[#FFB454] px-3 py-2 text-xs font-bold text-[#04121F]"
                      >
                        <ExternalLink className="h-3.5 w-3.5" /> {t("openPrefillBtn")}
                      </Link>
                    ) : null}

                    {/* Anonymous rating bar */}
                    <div className="flex items-center gap-2 pt-1 text-[10px] text-[#9BB4C7]">
                      <button
                        type="button"
                        onClick={() => void sendFeedback(turn, "helpful")}
                        className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 ${
                          feedbackSent[turn.id] === "helpful" ? "bg-[#7BD389]/25 text-[#7BD389]" : "hover:text-[#ECF6FA]"
                        }`}
                      >
                        <ThumbsUp className="h-3 w-3" /> {t("helpful")}
                      </button>
                      <button
                        type="button"
                        onClick={() => void sendFeedback(turn, "not_helpful")}
                        className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 ${
                          feedbackSent[turn.id] === "not_helpful" ? "bg-[#FFB454]/25 text-[#FFB454]" : "hover:text-[#ECF6FA]"
                        }`}
                      >
                        <ThumbsDown className="h-3 w-3" /> {t("notHelpful")}
                      </button>
                      <button
                        type="button"
                        onClick={() => void sendFeedback(turn, "wrong")}
                        className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 ${
                          feedbackSent[turn.id] === "wrong" ? "bg-[#FF6B6B]/25 text-[#FF6B6B]" : "hover:text-[#ECF6FA]"
                        }`}
                      >
                        <AlertTriangle className="h-3 w-3" /> {t("wrong")}
                      </button>
                    </div>
                  </div>
                );
              })
            )}

            {/* Quick Question Chips */}
            <div className="flex flex-wrap gap-1.5 pt-1">
              {(["q1", "q2", "q3", "q4", "q5"] as const).map((qk) => (
                <button
                  key={qk}
                  type="button"
                  disabled={sending}
                  onClick={() => void submitQuery(t(`chipsFarmer.${qk}`), false)}
                  className="rounded-full border border-[#8FD6E8]/25 bg-[#071A2C] px-2.5 py-1 text-left text-[11px] text-[#ECF6FA] hover:border-[#2DE2E6]"
                >
                  {t(`chipsFarmer.${qk}`)}
                </button>
              ))}
            </div>

            {errorMsg ? <p className="text-xs text-[#FF6B6B]">{errorMsg}</p> : null}
          </div>

          {/* Input + Tap-to-Speak Footer */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void submitQuery(inputText, false);
            }}
            className="flex items-center gap-1.5 border-t border-[#8FD6E8]/15 bg-[#071A2C]/90 p-2.5"
          >
            <button
              type="button"
              onClick={toggleMic}
              aria-label={listening ? t("micListening") : t("micListen")}
              className={`relative flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border transition ${
                listening
                  ? "border-[#FF6B6B] bg-[#FF6B6B]/20 text-[#FF6B6B]"
                  : "border-[#2DE2E6]/45 bg-[#2DE2E6]/15 text-[#2DE2E6]"
              }`}
            >
              {listening ? <MicOff className="h-5 w-5" /> : <Mic className="h-5 w-5" />}
            </button>

            {latest ? (
              <button
                type="button"
                onClick={() =>
                  speaking
                    ? stopSpeech()
                    : speakText(latest.resp.reply_text, latest.resp.bcp47_lang || bcp47ForLocale(activeLocale))
                }
                aria-label={speaking ? "Pause voice" : "Replay voice"}
                className="flex h-11 w-10 shrink-0 items-center justify-center rounded-xl border border-[#8FD6E8]/20 bg-[#04121F] text-[#7BD389]"
              >
                {speaking ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
              </button>
            ) : null}

            <input
              type="text"
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              placeholder={t("askPlaceholder")}
              className="h-11 min-w-0 flex-1 rounded-xl border border-[#8FD6E8]/20 bg-[#04121F] px-3 text-xs text-[#ECF6FA] placeholder-[#9BB4C7]/60 focus:border-[#2DE2E6] focus:outline-none"
            />
            <button
              type="submit"
              disabled={sending || !inputText.trim()}
              aria-label={t("sendBtn")}
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-[#2DE2E6] text-[#04121F] disabled:opacity-50"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>
        </aside>
      ) : null}
    </>
  );
}
