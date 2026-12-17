"""Pluggable Email delivery provider (Console mock default for local dev, Webhook stub for production)."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

from app.core.config import Settings
from app.core.url_safety import UnsafeExternalURLError, validate_safe_external_url

logger = logging.getLogger("qwater.email")


@dataclass
class DispatchedEmail:
    recipients: list[str]
    subject: str
    body_preview: str
    attachment_name: str | None
    sent_at: datetime


class EmailProvider(ABC):
    """Interface for outbound official notifications, alerts, and scheduled reports."""

    @abstractmethod
    async def send_email(
        self,
        *,
        recipients: list[str],
        subject: str,
        body: str,
        attachment_name: str | None = None,
        attachment_bytes: bytes | None = None,
    ) -> None:
        """Send an email to specified recipient addresses."""


class ConsoleEmailProvider(EmailProvider):
    """Logs emails cleanly to server console & stores dispatches in memory for automated tests."""

    recent_emails: list[DispatchedEmail] = []

    async def send_email(
        self,
        *,
        recipients: list[str],
        subject: str,
        body: str,
        attachment_name: str | None = None,
        attachment_bytes: bytes | None = None,
    ) -> None:
        msg = f"[Q-WATER AP DEV EMAIL] To={','.join(recipients)} Subject={subject} Attachment={attachment_name or 'none'}"
        logger.info("Console email dispatched", extra={"extra_fields": {"recipients": recipients, "subject": subject}})
        print(msg, flush=True)
        self.recent_emails.append(
            DispatchedEmail(
                recipients=list(recipients),
                subject=subject,
                body_preview=body[:240],
                attachment_name=attachment_name,
                sent_at=datetime.now(timezone.utc),
            )
        )


class WebhookEmailProvider(EmailProvider):
    """Generic HTTPS mail relay webhook provider for staging/production."""

    def __init__(self, webhook_url: str) -> None:
        self.webhook_url = webhook_url

    async def send_email(
        self,
        *,
        recipients: list[str],
        subject: str,
        body: str,
        attachment_name: str | None = None,
        attachment_bytes: bytes | None = None,
    ) -> None:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                self.webhook_url,
                json={
                    "to": recipients,
                    "subject": subject,
                    "body": body,
                    "attachment_name": attachment_name,
                    "has_attachment": attachment_bytes is not None,
                },
            )
            resp.raise_for_status()


def get_email_provider(settings: Settings) -> EmailProvider:
    if settings.email_provider == "webhook" and settings.email_webhook_url:
        try:
            safe_url = validate_safe_external_url(
                settings.email_webhook_url,
                is_prod=settings.app_env in {"staging", "production"},
            )
            return WebhookEmailProvider(safe_url)
        except UnsafeExternalURLError as exc:
            logger.error("Blocked unsafe Email webhook URL: %s", exc)
    return ConsoleEmailProvider()
