"""Pluggable SMS delivery provider (Console mock default for local dev, Webhook stub for production)."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

from app.core.config import Settings
from app.core.url_safety import UnsafeExternalURLError, validate_safe_external_url

logger = logging.getLogger("qwater.sms")


@dataclass
class DispatchedSMS:
    mobile_masked: str
    message_preview: str
    otp_code: str | None
    sent_at: datetime


class SMSProvider(ABC):
    """Interface for outbound farmer OTP & alert SMS messages."""

    @abstractmethod
    async def send_otp(self, *, mobile_e164: str, mobile_masked: str, otp_code: str, ttl_seconds: int) -> None:
        """Send an OTP code to a farmer mobile number."""

    @abstractmethod
    async def send_alert(self, *, mobile_e164: str, mobile_masked: str, text: str) -> None:
        """Send an operational allocation/request notification SMS."""


class ConsoleSMSProvider(SMSProvider):
    """Logs OTPs safely to console for local development & stores latest dispatches in memory for tests."""

    recent_messages: list[DispatchedSMS] = []

    def __init__(self, *, expose_otp_in_memory: bool = True) -> None:
        self.expose_otp_in_memory = expose_otp_in_memory

    async def send_otp(self, *, mobile_e164: str, mobile_masked: str, otp_code: str, ttl_seconds: int) -> None:
        msg = f"[Q-WATER AP DEV OTP] Mobile={mobile_masked} OTP={otp_code} (expires in {ttl_seconds}s)"
        logger.info(
            "Console SMS OTP dispatched",
            extra={"extra_fields": {"mobile": mobile_masked, "ttl_seconds": ttl_seconds, "mock_otp_preview": msg}},
        )
        # Emit clear local dev banner without putting OTP into structured DB audit logs
        print(msg, flush=True)
        if self.expose_otp_in_memory:
            self.recent_messages.append(
                DispatchedSMS(
                    mobile_masked=mobile_masked,
                    message_preview=msg,
                    otp_code=otp_code,
                    sent_at=datetime.now(timezone.utc),
                )
            )

    async def send_alert(self, *, mobile_e164: str, mobile_masked: str, text: str) -> None:
        msg = f"[Q-WATER AP DEV SMS] Mobile={mobile_masked}: {text}"
        logger.info("Console SMS alert dispatched", extra={"extra_fields": {"mobile": mobile_masked}})
        print(msg, flush=True)
        if self.expose_otp_in_memory:
            self.recent_messages.append(
                DispatchedSMS(
                    mobile_masked=mobile_masked,
                    message_preview=text,
                    otp_code=None,
                    sent_at=datetime.now(timezone.utc),
                )
            )


class WebhookSMSProvider(SMSProvider):
    """Generic HTTPS SMS gateway provider (MSG91 / Twilio / NIC DLT webhook)."""

    def __init__(self, webhook_url: str) -> None:
        self.webhook_url = webhook_url

    async def send_otp(self, *, mobile_e164: str, mobile_masked: str, otp_code: str, ttl_seconds: int) -> None:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                self.webhook_url,
                json={"to": mobile_e164, "template": "otp", "otp": otp_code, "ttl_seconds": ttl_seconds},
            )
            resp.raise_for_status()

    async def send_alert(self, *, mobile_e164: str, mobile_masked: str, text: str) -> None:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                self.webhook_url,
                json={"to": mobile_e164, "template": "alert", "text": text},
            )
            resp.raise_for_status()


def get_sms_provider(settings: Settings) -> SMSProvider:
    if settings.sms_provider == "webhook" and settings.sms_webhook_url:
        try:
            safe_url = validate_safe_external_url(
                settings.sms_webhook_url,
                is_prod=settings.app_env in {"staging", "production"},
            )
            return WebhookSMSProvider(safe_url)
        except UnsafeExternalURLError as exc:
            logger.error("Blocked unsafe SMS webhook URL: %s", exc)
    return ConsoleSMSProvider(expose_otp_in_memory=settings.app_env in {"development", "test"})
