"""Pluggable STT, TTS, and grounded LLM composer provider interfaces for Q-WATER AP Assistant."""

from __future__ import annotations

import base64
import io
import json
import logging
import re
import struct
import time
import urllib.request
import wave
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.assistant.grounding import sanitize_untrusted_text
from app.core.config import Settings, get_settings

logger = logging.getLogger("qwater.assistant.providers")

LOCALE_TO_BCP47: dict[str, str] = {
    "te": "te-IN",
    "hi": "hi-IN",
    "ta": "ta-IN",
    "en": "en-IN",
}


@dataclass(frozen=True)
class STTResult:
    transcript: str
    detected_locale: str
    confidence: float
    provider: str
    latency_ms: float
    warning: str | None = None


@dataclass(frozen=True)
class TTSResult:
    bcp47_lang: str
    provider: str
    low_bandwidth: bool
    audio_base64_wav: str | None = None
    content_type: str = "audio/wav"


class STTProvider(Protocol):
    async def transcribe(
        self,
        *,
        audio_bytes: bytes | None,
        locale_hint: str,
        transcript_hint: str | None = None,
    ) -> STTResult: ...


class TTSProvider(Protocol):
    async def synthesize(
        self,
        *,
        text: str,
        locale: str,
        low_bandwidth: bool = False,
        speed: float = 1.0,
    ) -> TTSResult: ...


class LocalWavIndicSTTProvider:
    """Offline-safe local STT adapter supporting Groq Whisper, WAV verification, webhook ASR & WebSpeech hints."""

    def __init__(
        self,
        *,
        webhook_url: str | None = None,
        groq_api_key: str | None = None,
        groq_stt_model: str = "whisper-large-v3-turbo",
        groq_base_url: str = "https://api.groq.com/openai/v1",
    ) -> None:
        self.webhook_url = webhook_url
        self.groq_api_key = groq_api_key
        self.groq_stt_model = groq_stt_model
        self.groq_base_url = groq_base_url.rstrip("/")

    async def transcribe(
        self,
        *,
        audio_bytes: bytes | None,
        locale_hint: str,
        transcript_hint: str | None = None,
    ) -> STTResult:
        t0 = time.perf_counter()

        if self.webhook_url and audio_bytes:
            # Pluggable Whisper / AI4Bharat IndicConformer external HTTP endpoint
            req = urllib.request.Request(
                self.webhook_url,
                data=audio_bytes,
                method="POST",
                headers={"Content-Type": "audio/wav", "X-Locale-Hint": locale_hint},
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return STTResult(
                    transcript=str(data.get("text") or ""),
                    detected_locale=str(data.get("locale") or locale_hint),
                    confidence=float(data.get("confidence", 0.85)),
                    provider="whisper_indic_webhook",
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

        if transcript_hint and transcript_hint.strip():
            # Browser Web Speech API or client-provided transcript paired cleanly with audio packet check
            conf = 0.86 if audio_bytes and len(audio_bytes) > 44 else 0.90
            return STTResult(
                transcript=transcript_hint.strip(),
                detected_locale=locale_hint,
                confidence=conf,
                provider="browser_webspeech_relay",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        if self.groq_api_key and audio_bytes and len(audio_bytes) > 100:
            try:
                async with httpx.AsyncClient(timeout=12.0) as client:
                    resp = await client.post(
                        f"{self.groq_base_url}/audio/transcriptions",
                        headers={"Authorization": f"Bearer {self.groq_api_key}"},
                        data={"model": self.groq_stt_model, "language": locale_hint},
                        files={"file": ("audio.webm", audio_bytes, "audio/webm")},
                    )
                if resp.status_code == 200:
                    tr_txt = str((resp.json() or {}).get("text") or "").strip()
                    if tr_txt:
                        return STTResult(
                            transcript=tr_txt,
                            detected_locale=locale_hint,
                            confidence=0.92,
                            provider=f"groq:{self.groq_stt_model}",
                            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                        )
            except Exception as exc:
                logger.warning("Groq Whisper STT unavailable (%s); continuing local fallback.", type(exc).__name__)

        # Fallback: inspect WAV bytes cleanly to avoid silent crash when no external ASR server is configured
        if audio_bytes and len(audio_bytes) >= 44 and audio_bytes[:4] == b"RIFF":
            try:
                with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
                    frames = wf.getnframes()
                    rate = max(1, wf.getframerate())
                    dur = frames / rate
                return STTResult(
                    transcript="",
                    detected_locale=locale_hint,
                    confidence=0.0,
                    provider="local_wav_inspector",
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    warning=f"Captured {dur:.1f}s WAV audio; configure Whisper/Indic ASR endpoint or use Chrome Web Speech for audio-only transcription.",
                )
            except Exception:
                pass

        return STTResult(
            transcript="",
            detected_locale=locale_hint,
            confidence=0.0,
            provider="local_fallback",
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            warning="No speech transcript captured; please type your question or tap a quick prompt.",
        )


class LocalBrowserAndWavTTSAdapter:
    """TTS adapter deferring to browser SpeechSynthesis by default with optional lightweight WAV acknowledgment."""

    async def synthesize(
        self,
        *,
        text: str,
        locale: str,
        low_bandwidth: bool = False,
        speed: float = 1.0,
    ) -> TTSResult:
        _ = (text, speed)
        bcp = LOCALE_TO_BCP47.get(locale, "en-IN")
        if low_bandwidth:
            return TTSResult(
                bcp47_lang=bcp,
                provider="browser_webspeech_deferred",
                low_bandwidth=True,
                audio_base64_wav=None,
            )

        # Tiny valid PCM WAV gentle confirmation chime (0.08s) so non-browser clients receive valid audio bytes if desired
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(8000)
            n_frames = 640
            pcm = b"".join(struct.pack("<h", int(1800 * ((i % 20) / 20.0 - 0.5))) for i in range(n_frames))
            wf.writeframes(pcm)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return TTSResult(
            bcp47_lang=bcp,
            provider="browser_webspeech+wav_tone",
            low_bandwidth=False,
            audio_base64_wav=b64,
        )


def get_stt_provider(settings: Settings | None = None) -> STTProvider:
    cfg = settings or get_settings()
    return LocalWavIndicSTTProvider(
        groq_api_key=None if cfg.app_env == "test" else cfg.resolved_groq_api_key,
        groq_stt_model=cfg.groq_stt_model,
        groq_base_url=cfg.groq_base_url,
    )


def get_tts_provider(settings: Settings | None = None) -> TTSProvider:
    _ = settings or get_settings()
    return LocalBrowserAndWavTTSAdapter()


class GroqAssistantClient:
    """Async Groq OpenAI-compatible tool-calling & grounded response client."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "qwen/qwen3.8-27b",
        fallback_models: list[str] | None = None,
        base_url: str = "https://api.groq.com/openai/v1",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.fallback_models = fallback_models or ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
        self.active_model = model
        self.base_url = base_url.rstrip("/")
        self.transport = transport

    async def _post_chat(self, payload: dict[str, Any], *, timeout_s: float = 12.0) -> dict[str, Any] | None:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        candidate_models = list(dict.fromkeys([self.model, *self.fallback_models]))
        try:
            async with httpx.AsyncClient(timeout=timeout_s, transport=self.transport) as client:
                for m_id in candidate_models:
                    body = {**payload, "model": m_id}
                    resp = await client.post(
                        f"{self.base_url}/chat/completions",
                        headers=headers,
                        json=body,
                    )
                    if resp.status_code == 200:
                        self.active_model = m_id
                        return dict(resp.json())
                    if resp.status_code in {404, 400}:
                        logger.warning("Groq model '%s' returned status=%s; trying next fallback.", m_id, resp.status_code)
                        continue
                    logger.warning("Groq chat completion returned status=%s", resp.status_code)
                    return None
            return None
        except Exception as exc:
            logger.warning("Groq request unavailable (%s); falling back to deterministic engine.", type(exc).__name__)
            return None

    async def select_tools(
        self,
        *,
        user_text: str,
        role_mode: str,
        locale: str,
        tool_schemas: list[dict[str, Any]],
        history: list[dict[str, str]],
    ) -> list[tuple[str, dict[str, Any]]] | None:
        """Ask Groq in JSON mode to select up to 3 relevant RBAC-scoped read tools."""
        tool_catalog_lines = [
            f"- {s['function']['name']}: {s['function']['description']}"
            for s in tool_schemas
        ]
        sys_msg = (
            "You are the Q-WATER AP tool planner. Select 1 to 3 read-only backend tools needed to answer the user accurately.\n"
            f"Caller role: '{role_mode}' | Active language: '{locale}'.\n"
            "Available tools (STRICTLY choose only exact tool names from this list):\n"
            + "\n".join(tool_catalog_lines)
            + "\nRespond with valid JSON ONLY matching: "
            '{"tools": [{"name": "<exact_tool_name>", "args": {}}]}. '
            'For simple greetings with no data needed, return {"tools": []}. '
            'If preparing a water request draft, use "name": "prepare_water_request_prefill" with optional args '
            '{"crop": "...", "acres": 2, "reason": "delayed_canal_supply|crop_stage_critical|low_rainfall|pump_failure|other"}.'
        )
        msgs: list[dict[str, str]] = [{"role": "system", "content": sys_msg}]
        for turn in history[-4:]:
            if turn.get("user"):
                msgs.append({"role": "user", "content": sanitize_untrusted_text(turn["user"], max_len=200)})
            if turn.get("assistant"):
                msgs.append({"role": "assistant", "content": sanitize_untrusted_text(turn["assistant"], max_len=200)})
        msgs.append({"role": "user", "content": user_text[:800]})

        data = await self._post_chat(
            {
                "model": self.model,
                "messages": msgs,
                "response_format": {"type": "json_object"},
                "temperature": 0.0,
                "max_tokens": 350,
            },
            timeout_s=10.0,
        )
        if not data:
            return None

        choices = data.get("choices") or []
        if not choices:
            return None
        message = choices[0].get("message") or {}

        selected: list[tuple[str, dict[str, Any]]] = []
        raw_content = str(message.get("content") or "").strip()
        if raw_content:
            raw_content = re.sub(r"<think>.*?</think>", "", raw_content, flags=re.DOTALL).strip()
            try:
                parsed = json.loads(raw_content)
                for item in (parsed.get("tools") or [])[:3]:
                    if isinstance(item, str) and item.strip():
                        selected.append((item.strip(), {}))
                    elif isinstance(item, dict) and item.get("name"):
                        args = item.get("args") or {}
                        selected.append((str(item["name"]).strip(), args if isinstance(args, dict) else {}))
            except Exception:
                pass

        for tc in (message.get("tool_calls") or [])[:3]:
            fn = tc.get("function") or {}
            name = str(fn.get("name") or "").strip()
            raw_args = fn.get("arguments") or "{}"
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except Exception:
                parsed_args = {}
            if name:
                selected.append((name, parsed_args if isinstance(parsed_args, dict) else {}))
        return selected

    async def compose_grounded_reply(
        self,
        *,
        user_text: str,
        role_mode: str,
        locale: str,
        tool_results: dict[str, dict[str, Any]],
        history: list[dict[str, str]],
    ) -> str | None:
        """Generate an accurate, plain-language response strictly grounded in backend tool JSON."""
        lang_names = {
            "te": "Telugu (తెలుగు script)",
            "hi": "Hindi (हिन्दी Devanagari script)",
            "ta": "Tamil (தமிழ் script)",
            "en": "English",
        }
        target_lang = lang_names.get(locale, "English")
        sys_msg = (
            "You are the Q-WATER AP Informational Water Assistant. Follow ALL rules strictly:\n"
            f"1. Reply accurately and concisely in {target_lang}, directly answering the user's question.\n"
            f"2. Caller role: {role_mode}. You are READ-ONLY: never approve allocations, promise water, or instruct dam/gate operations.\n"
            "3. STRICT NUMERIC GROUNDING: Use ONLY exact numeric values present verbatim in the JSON tool outputs below "
            "(plus static official numbers 1800-425-0000 for Helpline and 112 for emergencies). "
            "Do NOT compute differences, sums, ratios, or unprovided units, do NOT write numbered lists like '1.' or '2.' (use plain sentences or '-' bullets), and write numeric counts as digits matching JSON cleanly.\n"
            "4. If tool JSON has 'found': false or missing metrics, state honestly that data is not yet available/published.\n"
            "5. If any tool JSON has 'is_demo': true, clearly mention '(Demo / Estimated data)' in the reply."
        )
        msgs: list[dict[str, str]] = [{"role": "system", "content": sys_msg}]
        for turn in history[-3:]:
            if turn.get("user"):
                msgs.append({"role": "user", "content": sanitize_untrusted_text(turn["user"], max_len=160)})
            if turn.get("assistant"):
                msgs.append({"role": "assistant", "content": sanitize_untrusted_text(turn["assistant"], max_len=160)})
        user_payload = (
            f"User question: {user_text[:800]}\n\n"
            f"Authorized backend tool outputs (JSON):\n{json.dumps(tool_results, ensure_ascii=False)}"
        )
        msgs.append({"role": "user", "content": user_payload})

        data = await self._post_chat(
            {
                "model": self.model,
                "messages": msgs,
                "temperature": 0.15,
                "max_tokens": 650,
            },
            timeout_s=12.0,
        )
        if not data:
            return None
        choices = data.get("choices") or []
        if not choices:
            return None
        content = str(((choices[0].get("message") or {}).get("content")) or "").strip()
        content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
        return content or None


def get_groq_client(settings: Settings | None = None) -> GroqAssistantClient | None:
    cfg = settings or get_settings()
    if cfg.assistant_llm_provider not in {"groq", "openai_compatible"}:
        return None
    if cfg.app_env == "test":
        return None
    key = cfg.resolved_groq_api_key
    if not key:
        return None
    return GroqAssistantClient(
        api_key=key,
        model=cfg.groq_model,
        fallback_models=cfg.groq_fallback_models,
        base_url=cfg.groq_base_url,
    )
