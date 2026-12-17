"""Multilingual grounded voice & text assistant endpoints, rate limits, anonymized feedback & analytics."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from typing import Any, AsyncGenerator, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_principal, require_permission
from app.assistant.engine import process_assistant_query
from app.assistant.grounding import sanitize_untrusted_text
from app.assistant.providers import get_stt_provider
from app.assistant.tools import ASSISTANT_TOOL_CATALOG
from app.core.config import Settings, get_settings
from app.db.base import get_db_session
from app.models.auth import User
from app.models.iot import AssistantAnalyticsEvent, AssistantFeedback
from app.policy.rbac import Permission, Principal, RoleId
from app.schemas.iot_gw_assistant import (
    AssistantChatRequest,
    AssistantChatResponse,
    AssistantFeedbackRequest,
)
from app.services.rate_limit import enforce_rate_limit
from app.services.redis_client import get_redis

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.get("/tools")
async def list_assistant_tools(
    principal: Principal = Depends(get_current_principal),
) -> list[dict[str, Any]]:
    """Return read-only backend tools documented for caller's role."""
    is_farmer = principal.role == RoleId.FARMER
    return [
        t
        for t in ASSISTANT_TOOL_CATALOG
        if (is_farmer and t["mode"] in {"farmer", "both"})
        or (not is_farmer and t["mode"] in {"official", "both"})
    ]


@router.post("/chat", response_model=AssistantChatResponse)
async def assistant_chat(
    payload: AssistantChatRequest,
    principal: Principal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> Any:
    """Text turn against multilingual RBAC-scoped grounded assistant (supports optional SSE stream)."""
    redis = await get_redis(settings)
    await enforce_rate_limit(
        redis,
        bucket=f"asst:chat:{principal.user_id}",
        max_requests=settings.assistant_rate_limit_per_min,
        window_seconds=60,
    )

    user_row = await db.get(User, principal.user_id)
    default_loc = payload.preferred_locale or (user_row.preferred_locale if user_row else "en")

    reply = await process_assistant_query(
        db,
        principal=principal,
        text=payload.text,
        session_id=payload.session_id,
        preferred_locale=default_loc,
        low_bandwidth=payload.low_bandwidth,
        speech_speed=payload.speech_speed,
        input_mode="text",
    )
    await db.commit()

    resp_obj = AssistantChatResponse(
        reply_text=reply.reply_text,
        transcript=payload.text,
        detected_locale=reply.detected_locale,
        effective_locale=reply.effective_locale,
        intent=reply.intent,
        tools_called=reply.tools_called,
        source_citation=reply.source_citation,
        is_demo=reply.is_demo,
        is_estimated=reply.is_estimated,
        grounding_passed=reply.grounding_passed,
        was_fallback=reply.was_fallback,
        was_refusal=reply.was_refusal,
        latency_ms=reply.latency_ms,
        bcp47_lang=reply.tts.bcp47_lang,
        audio_base64_wav=reply.tts.audio_base64_wav,
        low_bandwidth=reply.tts.low_bandwidth,
        guided_prefill=reply.guided_prefill,
        status_badge=reply.status_badge,
        disclaimer=reply.disclaimer,
    )

    if payload.stream:
        async def _stream_gen() -> AsyncGenerator[str, None]:
            words = resp_obj.reply_text.split(" ")
            for i in range(0, len(words), 4):
                chunk = " ".join(words[i : i + 4]) + " "
                yield f"event: chunk\ndata: {json.dumps({'text': chunk})}\n\n"
            yield f"event: done\ndata: {resp_obj.model_dump_json()}\n\n"

        return StreamingResponse(_stream_gen(), media_type="text/event-stream")

    return resp_obj


@router.post("/voice", response_model=AssistantChatResponse)
async def assistant_voice(
    audio_file: UploadFile | None = File(default=None),
    transcript_hint: str | None = Form(default=None),
    locale: Literal["en", "te", "hi", "ta"] = Form(default="en"),
    session_id: str = Form(default="default"),
    low_bandwidth: bool = Form(default=False),
    speed: float = Form(default=1.0),
    retain_audio_consent: bool = Form(default=False),
    principal: Principal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> AssistantChatResponse:
    """Voice turn: transcribe via STT adapter -> RBAC tools -> grounded reply -> drop audio by default."""
    redis = await get_redis(settings)
    await enforce_rate_limit(
        redis,
        bucket=f"asst:voice:{principal.user_id}",
        max_requests=settings.assistant_voice_rate_limit_per_min,
        window_seconds=60,
    )

    audio_bytes: bytes | None = None
    if audio_file is not None:
        audio_bytes = await audio_file.read()
        if len(audio_bytes) > 5 * 1024 * 1024:
            raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="Voice sample exceeds 5 MB limit.")

    stt_res = await get_stt_provider(settings).transcribe(
        audio_bytes=audio_bytes,
        locale_hint=locale,
        transcript_hint=transcript_hint,
    )
    # Never store voice audio by default (`retain_audio_consent=false` clears buffer immediately)
    if not retain_audio_consent:
        audio_bytes = None

    effective_query = stt_res.transcript.strip() or (transcript_hint or "").strip()
    if not effective_query:
        return AssistantChatResponse(
            reply_text=stt_res.warning or "Could not capture clear speech; please type or tap a quick button.",
            transcript="",
            detected_locale=locale,
            effective_locale=locale,
            intent="stt_unavailable_fallback",
            tools_called=[],
            source_citation="Voice Input Adapter",
            is_demo=False,
            is_estimated=False,
            grounding_passed=True,
            was_fallback=True,
            was_refusal=False,
            latency_ms=stt_res.latency_ms,
            bcp47_lang="te-IN" if locale == "te" else ("hi-IN" if locale == "hi" else ("ta-IN" if locale == "ta" else "en-IN")),
            audio_base64_wav=None,
            low_bandwidth=low_bandwidth,
            guided_prefill=None,
            disclaimer="Informational assistant only. Cannot approve allocations, modify water shares, or operate dams/canals.",
        )

    reply = await process_assistant_query(
        db,
        principal=principal,
        text=effective_query,
        session_id=session_id,
        preferred_locale=locale,
        low_bandwidth=low_bandwidth,
        speech_speed=max(0.6, min(1.6, speed)),
        input_mode="voice",
    )
    await db.commit()
    return AssistantChatResponse(
        reply_text=reply.reply_text,
        transcript=effective_query,
        detected_locale=reply.detected_locale,
        effective_locale=reply.effective_locale,
        intent=reply.intent,
        tools_called=reply.tools_called,
        source_citation=reply.source_citation,
        is_demo=reply.is_demo,
        is_estimated=reply.is_estimated,
        grounding_passed=reply.grounding_passed,
        was_fallback=reply.was_fallback,
        was_refusal=reply.was_refusal,
        latency_ms=round(stt_res.latency_ms + reply.latency_ms, 2),
        bcp47_lang=reply.tts.bcp47_lang,
        audio_base64_wav=reply.tts.audio_base64_wav,
        low_bandwidth=reply.tts.low_bandwidth,
        guided_prefill=reply.guided_prefill,
        status_badge=reply.status_badge,
        disclaimer=reply.disclaimer,
    )


@router.post("/feedback")
async def submit_assistant_feedback(
    payload: AssistantFeedbackRequest,
    principal: Principal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Store anonymized helpfulness rating with zero personal farmer identity."""
    sess_hash = hashlib.sha256(f"{principal.user_id}:{payload.session_id}".encode("utf-8")).hexdigest()[:24]
    role_mode = "farmer" if principal.role == RoleId.FARMER else "official"
    fb = AssistantFeedback(
        session_hash=sess_hash,
        role_mode=role_mode,
        locale=payload.locale,
        intent=payload.intent,
        rating=payload.rating,
        comment_redacted=sanitize_untrusted_text(payload.comment, max_len=240) if payload.comment else None,
    )
    db.add(fb)
    await db.commit()
    return {"id": fb.id, "recorded": True}


@router.get("/analytics")
async def get_assistant_analytics(
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Anonymized admin analytics view (no personal farmer data)."""
    if principal.role == RoleId.FARMER:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Assistant analytics are restricted to officials.")

    events = list((await db.execute(select(AssistantAnalyticsEvent).order_by(AssistantAnalyticsEvent.created_at.desc()).limit(1000))).scalars().all())
    fb_rows = list((await db.execute(select(AssistantFeedback).order_by(AssistantFeedback.created_at.desc()).limit(500))).scalars().all())

    tot = len(events)
    lang_counts = Counter(e.locale for e in events)
    topic_counts = Counter(e.topic_label for e in events)
    unanswered_counts = Counter(e.topic_label for e in events if e.was_fallback)
    fb_counts = Counter(f.rating for f in fb_rows)

    fallback_rate = round((sum(1 for e in events if e.was_fallback) / max(1, tot)) * 100.0, 1)
    grounding_pass_rate = round((sum(1 for e in events if e.grounding_passed) / max(1, tot)) * 100.0, 1)
    median_lat = round(sorted(e.latency_ms for e in events)[tot // 2], 1) if tot > 0 else 0.0

    return {
        "total_turns": tot,
        "status_badge": "demo_validated_only",
        "languages_used": dict(lang_counts),
        "top_topics": [{"topic": k, "count": v} for k, v in topic_counts.most_common(8)],
        "unanswered_topics": [{"topic": k, "count": v} for k, v in unanswered_counts.most_common(5)],
        "fallback_rate_pct": fallback_rate,
        "grounding_pass_rate_pct": grounding_pass_rate,
        "median_latency_ms": median_lat,
        "feedback_summary": dict(fb_counts),
        "recent_feedback_anonymous": [
            {
                "role_mode": f.role_mode,
                "locale": f.locale,
                "intent": f.intent,
                "rating": f.rating,
                "comment": f.comment_redacted,
                "created_at": f.created_at.isoformat(),
            }
            for f in fb_rows[:12]
        ],
    }
