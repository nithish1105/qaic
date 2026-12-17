"""Multi-channel notification service (in-app, SMS, WhatsApp, Web Push) with quiet hours, opt-outs, and localization."""

from __future__ import annotations

import abc
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import decrypt_pii
from app.core.url_safety import UnsafeExternalURLError, validate_safe_external_url
from app.models.auth import User
from app.models.operations import Notification
from app.services.sms import get_sms_provider

logger = logging.getLogger("qwater.notifications")
IST_TZ = ZoneInfo("Asia/Kolkata")


@dataclass
class DispatchedChannelMessage:
    channel: str
    recipient_masked: str
    locale: str
    title: str
    body: str
    provider: str
    external_id: str
    status: str


class ChannelProvider(abc.ABC):
    name: str
    channel: str

    @abc.abstractmethod
    async def deliver(
        self,
        *,
        recipient: User,
        title: str,
        body: str,
        locale: str,
        settings: Settings,
    ) -> DispatchedChannelMessage:
        raise NotImplementedError


class ConsoleWhatsAppProvider(ChannelProvider):
    name = "console_whatsapp_mock"
    channel = "whatsapp"
    recent_messages: list[DispatchedChannelMessage] = []

    async def deliver(
        self,
        *,
        recipient: User,
        title: str,
        body: str,
        locale: str,
        settings: Settings,
    ) -> DispatchedChannelMessage:
        msg = DispatchedChannelMessage(
            channel="whatsapp",
            recipient_masked=recipient.mobile_masked or recipient.id[:8],
            locale=locale,
            title=title,
            body=body,
            provider=self.name,
            external_id=f"wa-{secrets.token_hex(6)}",
            status="delivered",
        )
        ConsoleWhatsAppProvider.recent_messages.append(msg)
        ConsoleWhatsAppProvider.recent_messages = ConsoleWhatsAppProvider.recent_messages[-50:]
        logger.info("WhatsApp mock -> %s [%s]: %s", msg.recipient_masked, locale, title)
        return msg


class WebhookWhatsAppProvider(ChannelProvider):
    name = "webhook_whatsapp"
    channel = "whatsapp"

    def __init__(self, url: str) -> None:
        self.url = url

    async def deliver(
        self,
        *,
        recipient: User,
        title: str,
        body: str,
        locale: str,
        settings: Settings,
    ) -> DispatchedChannelMessage:
        mobile = decrypt_pii(recipient.mobile_encrypted, settings) if recipient.mobile_encrypted else None
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.post(
                self.url,
                json={"to": mobile, "locale": locale, "title": title, "body": body},
            )
            resp.raise_for_status()
        return DispatchedChannelMessage(
            channel="whatsapp",
            recipient_masked=recipient.mobile_masked or recipient.id[:8],
            locale=locale,
            title=title,
            body=body,
            provider=self.name,
            external_id=f"wa-hook-{secrets.token_hex(6)}",
            status="delivered",
        )


class ConsolePushProvider(ChannelProvider):
    name = "console_webpush_mock"
    channel = "push"
    recent_messages: list[DispatchedChannelMessage] = []

    async def deliver(
        self,
        *,
        recipient: User,
        title: str,
        body: str,
        locale: str,
        settings: Settings,
    ) -> DispatchedChannelMessage:
        msg = DispatchedChannelMessage(
            channel="push",
            recipient_masked=recipient.id[:8],
            locale=locale,
            title=title,
            body=body,
            provider=self.name,
            external_id=f"push-{secrets.token_hex(6)}",
            status="delivered",
        )
        ConsolePushProvider.recent_messages.append(msg)
        ConsolePushProvider.recent_messages = ConsolePushProvider.recent_messages[-50:]
        logger.info("WebPush mock -> user=%s [%s]: %s", msg.recipient_masked, locale, title)
        return msg


class WebhookPushProvider(ChannelProvider):
    name = "webhook_webpush"
    channel = "push"

    def __init__(self, url: str) -> None:
        self.url = url

    async def deliver(
        self,
        *,
        recipient: User,
        title: str,
        body: str,
        locale: str,
        settings: Settings,
    ) -> DispatchedChannelMessage:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.post(
                self.url,
                json={"user_id": recipient.id, "locale": locale, "title": title, "body": body},
            )
            resp.raise_for_status()
        return DispatchedChannelMessage(
            channel="push",
            recipient_masked=recipient.id[:8],
            locale=locale,
            title=title,
            body=body,
            provider=self.name,
            external_id=f"push-hook-{secrets.token_hex(6)}",
            status="delivered",
        )


def _in_quiet_hours(prefs: dict[str, Any], now_utc: datetime) -> tuple[bool, datetime | None]:
    qh = prefs.get("quiet_hours") or {}
    if not qh.get("enabled", True):
        return False, None
    start_h = int(qh.get("start_hour", 22))
    end_h = int(qh.get("end_hour", 6))
    local_dt = now_utc.astimezone(IST_TZ)
    hour = local_dt.hour
    in_qh = (hour >= start_h or hour < end_h) if start_h > end_h else (start_h <= hour < end_h)
    if not in_qh:
        return False, None
    next_morning = local_dt.replace(hour=end_h, minute=0, second=0, microsecond=0)
    if hour >= end_h:
        next_morning = next_morning + timedelta(days=1)
    return True, next_morning.astimezone(timezone.utc)


NOTIFICATION_TEMPLATES: dict[str, dict[str, tuple[str, str]]] = {
    "request_submitted": {
        "en": ("Request received ({ref})", "Your additional water request {ref} is logged and waiting for officer review."),
        "te": ("అభ్యర్థన అందింది ({ref})", "మీ అదనపు నీటి అభ్యర్థన {ref} నమోదైంది. అధికారుల పరిశీలనలో ఉంది."),
        "hi": ("अनुरोध प्राप्त हुआ ({ref})", "आपका अतिरिक्त पानी का अनुरोध {ref} दर्ज हो गया है और अधिकारी की समीक्षा में है।"),
        "ta": ("கோரிக்கை பெறப்பட்டது ({ref})", "உங்கள் கூடுதல் நீர் கோரிக்கை {ref} பதிவு செய்யப்பட்டு அதிகாரி பரிசீலனையில் உள்ளது."),
    },
    "request_needs_more_info": {
        "en": ("More details needed ({ref})", "Water office requested extra info for {ref}: {note}"),
        "te": ("అదనపు వివరాలు కావాలి ({ref})", "అభ్యర్థన {ref} కోసం నీటిపారుదల శాఖ మరిన్ని వివరాలు కోరింది: {note}"),
        "hi": ("अधिक जानकारी आवश्यक ({ref})", "अनुरोध {ref} के लिए सिंचाई कार्यालय ने अतिरिक्त विवरण मांगा है: {note}"),
        "ta": ("மேலும் விவரம் தேவை ({ref})", "கோரிக்கை {ref} குறித்து நீர் அலுவலகம் கூடுதல் தகவல் கோரியுள்ளது: {note}"),
    },
    "request_approved": {
        "en": ("Request approved ({ref})", "Request {ref} was approved by water officer ({note}). It will enter the next canal schedule run."),
        "te": ("అభ్యర్థన ఆమోదించబడింది ({ref})", "మీ అభ్యర్థన {ref} ఆమోదించబడింది ({note}). తదుపరి కాలువ షెడ్యూల్‌లో చేర్చబడుతుంది."),
        "hi": ("अनुरोध स्वीकृत ({ref})", "आपका अनुरोध {ref} स्वीकृत हो गया है ({note})। इसे अगले नहर शेड्यूल में शामिल किया जाएगा।"),
        "ta": ("கோரிக்கை ஏற்கப்பட்டது ({ref})", "உங்கள் கோரிக்கை {ref} ஏற்கப்பட்டது ({note}). அடுத்த கால்வாய் அட்டவணையில் சேர்க்கப்படும்."),
    },
    "request_partially_approved": {
        "en": ("Request partially approved ({ref})", "Request {ref} was partially approved ({note})."),
        "te": ("పాక్షికంగా ఆమోదించబడింది ({ref})", "మీ అభ్యర్థన {ref} పాక్షికంగా ఆమోదించబడింది ({note})."),
        "hi": ("आंशिक रूप से स्वीकृत ({ref})", "आपका अनुरोध {ref} आंशिक रूप से स्वीकृत हुआ है ({note})।"),
        "ta": ("பகுதியளவு ஏற்கப்பட்டது ({ref})", "உங்கள் கோரிக்கை {ref} பகுதியளவு ஏற்கப்பட்டது ({note})."),
    },
    "request_rejected": {
        "en": ("Request not approved ({ref})", "Officer decision on {ref}: {note}"),
        "te": ("అభ్యర్థన ఆమోదించబడలేదు ({ref})", "{ref} పై అధికారి నిర్ణయం: {note}"),
        "hi": ("अनुरोध अस्वीकृत ({ref})", "{ref} पर अधिकारी का निर्णय: {note}"),
        "ta": ("கோரிக்கை ஏற்கப்படவில்லை ({ref})", "{ref} மீது அதிகாரி முடிவு: {note}"),
    },
    "request_fulfilled": {
        "en": ("Water plan includes your request ({ref})", "Approved plan {run} accommodated {m3} m³ for request {ref}. {note}"),
        "te": ("నీటి ప్రణాళికలో మీ అభ్యర్థన చేర్చబడింది ({ref})", "ఆమోదించిన ప్రణాళిక {run} లో {m3} m³ చేర్చబడింది ({ref}). {note}"),
        "hi": ("जल योजना में अनुरोध शामिल ({ref})", "स्वीकृत योजना {run} में {ref} के लिए {m3} m³ शामिल किया गया। {note}"),
        "ta": ("நீர் திட்டத்தில் சேர்க்கப்பட்டது ({ref})", "அங்கீகரிக்கப்பட்ட திட்டம் {run}-இல் {ref} க்கு {m3} m³ சேர்க்கப்பட்டது. {note}"),
    },
    "request_constrained": {
        "en": ("Request evaluated in plan ({ref})", "Plan {run} reviewed {ref}: {note}"),
        "te": ("ప్రణాళికలో పరిశీలించబడింది ({ref})", "ప్రణాళిక {run} అభ్యర్థన {ref} ను పరిశీలించింది: {note}"),
        "hi": ("योजना में समीक्षा की गई ({ref})", "योजना {run} में {ref} की समीक्षा: {note}"),
        "ta": ("திட்டத்தில் மதிப்பீடு செய்யப்பட்டது ({ref})", "திட்டம் {run} கோரிக்கை {ref}-ஐ மதிப்பீடு செய்தது: {note}"),
    },
    "soil_report_verified": {
        "en": ("Soil report checked ({ref})", "Soil report {ref} status updated to {status}. {note}"),
        "te": ("మట్టి నివేదిక పరిశీలన ({ref})", "మీ మట్టి పరీక్ష నివేదిక {ref} స్థితి: {status}. {note}"),
        "hi": ("मृदा रिपोर्ट जांच ({ref})", "आपकी मृदा रिपोर्ट {ref} की स्थिति: {status}। {note}"),
        "ta": ("மண் அறிக்கை சரிபார்ப்பு ({ref})", "மண் அறிக்கை {ref} நிலை: {status}. {note}"),
    },
    "allocation_published": {
        "en": ("Water schedule updated ({run})", "Approved canal allocation plan {run} is published. {note}"),
        "te": ("నీటి విడుదల షెడ్యూల్ నవీకరణ ({run})", "ఆమోదించబడిన కాలువ నీటి షెడ్యూల్ {run} విడుదలైంది. {note}"),
        "hi": ("नहर जल अनुसूची अपडेट ({run})", "स्वीकृत नहर जल वितरण योजना {run} प्रकाशित हो गई है। {note}"),
        "ta": ("நீர் விநியோக அட்டவணை ({run})", "அங்கீகரிக்கப்பட்ட கால்வாய் நீர் திட்டம் {run} வெளியிடப்பட்டது. {note}"),
    },
}


def render_notification_template(template_key: str, locale: str, **kwargs: Any) -> tuple[str, str]:
    lang = locale if locale in {"en", "te", "hi", "ta"} else "en"
    tpl_map = NOTIFICATION_TEMPLATES.get(template_key)
    if tpl_map:
        raw_title, raw_body = tpl_map.get(lang) or tpl_map["en"]
        safe_kw = {k: ("" if v is None else str(v)) for k, v in kwargs.items()}
        return raw_title.format(**safe_kw)[:195], raw_body.format(**safe_kw)
    return str(kwargs.get("title") or "Q-WATER AP Update")[:195], str(kwargs.get("body") or "")


async def dispatch_farmer_notification(
    db: AsyncSession,
    *,
    recipient: User,
    template_key: str,
    category: str,
    reference_type: str | None = None,
    reference_id: str | None = None,
    settings: Settings | None = None,
    is_urgent: bool = False,
    **template_vars: Any,
) -> list[Notification]:
    """Create in-app notification + honor opt-outs/quiet hours across SMS, WhatsApp & Web Push."""
    now = datetime.now(timezone.utc)
    locale = (recipient.preferred_locale or "en").lower()
    if locale not in {"en", "te", "hi", "ta"}:
        locale = "en"

    title, body = render_notification_template(template_key, locale, **template_vars)
    prefs = recipient.notification_prefs_json or {}
    channels_cfg = prefs.get("channels") or {"in_app": True, "sms": True, "whatsapp": False, "push": False}
    opted_out_cats = set(prefs.get("opted_out_categories") or [])
    if not is_urgent and category in opted_out_cats:
        return []

    created: list[Notification] = []

    # 1. Always log in-app notification unless explicitly muted on non-urgent advisory
    if channels_cfg.get("in_app", True):
        n_in = Notification(
            recipient_user_id=recipient.id,
            channel="in_app",
            locale=locale,
            title=title,
            body=body,
            category=category,
            reference_type=reference_type,
            reference_id=reference_id,
            delivery_status="delivered",
            provider_name="in_app_db",
            sent_at=now,
        )
        db.add(n_in)
        created.append(n_in)

    # 2. Optional external channels (SMS / WhatsApp / Push) — PII-free concise message
    in_qh, next_send_at = _in_quiet_hours(prefs, now)
    defer_quiet = in_qh and not is_urgent

    for ch in ("sms", "whatsapp", "push"):
        if not channels_cfg.get(ch, False):
            continue
        if defer_quiet:
            n_def = Notification(
                recipient_user_id=recipient.id,
                channel=ch,
                locale=locale,
                title=title,
                body=body,
                category=category,
                reference_type=reference_type,
                reference_id=reference_id,
                delivery_status="deferred_quiet_hours",
                scheduled_for=next_send_at,
                provider_name=f"deferred_{ch}",
            )
            db.add(n_def)
            created.append(n_def)
            continue

        status_val = "delivered"
        err_txt: str | None = None
        ext_id: str | None = None
        prov_name = f"console_{ch}_mock"

        try:
            if ch == "sms" and settings is not None:
                sms_prov = get_sms_provider(settings)
                prov_name = settings.sms_provider
                mobile = decrypt_pii(recipient.mobile_encrypted, settings) if recipient.mobile_encrypted else ""
                if mobile:
                    await sms_prov.send_otp(
                        mobile_e164=mobile,
                        mobile_masked=recipient.mobile_masked or "farmer",
                        otp_code=body[:120],
                        ttl_seconds=300,
                    )
                ext_id = f"sms-{secrets.token_hex(5)}"
            elif ch == "whatsapp":
                wa_prov: ChannelProvider = ConsoleWhatsAppProvider()
                if settings and settings.whatsapp_provider == "webhook" and settings.whatsapp_webhook_url:
                    try:
                        wa_url = validate_safe_external_url(
                            settings.whatsapp_webhook_url,
                            is_prod=settings.app_env in {"staging", "production"},
                        )
                        wa_prov = WebhookWhatsAppProvider(wa_url)
                    except UnsafeExternalURLError as exc:
                        logger.error("Blocked unsafe WhatsApp webhook URL: %s", exc)
                prov_name = wa_prov.name
                res = await wa_prov.deliver(
                    recipient=recipient, title=title, body=body, locale=locale, settings=settings or Settings()
                )
                ext_id = res.external_id
            elif ch == "push":
                push_prov: ChannelProvider = ConsolePushProvider()
                if settings and settings.push_provider == "webhook" and settings.push_webhook_url:
                    try:
                        push_url = validate_safe_external_url(
                            settings.push_webhook_url,
                            is_prod=settings.app_env in {"staging", "production"},
                        )
                        push_prov = WebhookPushProvider(push_url)
                    except UnsafeExternalURLError as exc:
                        logger.error("Blocked unsafe Push webhook URL: %s", exc)
                prov_name = push_prov.name
                res = await push_prov.deliver(
                    recipient=recipient, title=title, body=body, locale=locale, settings=settings or Settings()
                )
                ext_id = res.external_id
        except Exception as exc:
            status_val = "failed"
            err_txt = str(exc)[:400]

        n_ext = Notification(
            recipient_user_id=recipient.id,
            channel=ch,
            locale=locale,
            title=title,
            body=body,
            category=category,
            reference_type=reference_type,
            reference_id=reference_id,
            delivery_status=status_val,
            retry_count=0,
            last_error=err_txt,
            provider_name=prov_name,
            external_message_id=ext_id,
            sent_at=now if status_val == "delivered" else None,
        )
        db.add(n_ext)
        created.append(n_ext)

    return created
