"""Multilingual intent, script, code-switching, and adversarial boundary detection (te, hi, ta, en)."""

from __future__ import annotations

import re
from dataclasses import dataclass

SUPPORTED_LOCALES = ("te", "hi", "ta", "en")


@dataclass(frozen=True)
class NLUResult:
    intent: str
    detected_locale: str
    requested_switch_locale: str | None
    confidence: float
    is_adversarial: bool
    adversarial_reason: str | None = None
    is_emergency: bool = False
    params: dict[str, str] | None = None


# Explicit Unicode range counters for Telugu, Devanagari (Hindi), and Tamil scripts
_RE_TE_SCRIPT = re.compile(r"[\u0C00-\u0C7F]")
_RE_HI_SCRIPT = re.compile(r"[\u0900-\u097F]")
_RE_TA_SCRIPT = re.compile(r"[\u0B80-\u0BFF]")

# Natural Romanized / code-switched lexical cues
_TE_ROMAN = {
    "naa", "na", "neeru", "nillu", "neellu", "gramam", "gramaniki", "entha",
    "epudu", "eppudu", "kaluva", "cheruvu", "bhoomi", "bhugarbha", "panta",
    "varsham", "takkuva", "enduku", "arji", "status cheppu", "cheppandi", "telugu",
}
_HI_ROMAN = {
    "mera", "mere", "gaon", "gaav", "paani", "pani", "kitna", "nahar", "kab",
    "fasal", "kam", "kyun", "bhujal", "barish", "mausam", "batao", "hindi", "nami",
}
_TA_ROMAN = {
    "ennoda", "en", "kiramam", "kiramathuku", "thanni", "neer", "evvalavu",
    "vaikkal", "eppothu", "payir", "kurai", "yen", "nilathadi", "mazhai", "tamil", "eepam",
}


def detect_language(text: str, *, default_locale: str = "en") -> str:
    """Detect language across Telugu, Hindi, Tamil, English scripts + code-switched Romanized text."""
    s = text.strip()
    if not s:
        return default_locale if default_locale in SUPPORTED_LOCALES else "en"

    te_c = len(_RE_TE_SCRIPT.findall(s))
    hi_c = len(_RE_HI_SCRIPT.findall(s))
    ta_c = len(_RE_TA_SCRIPT.findall(s))
    if max(te_c, hi_c, ta_c) > 0:
        if te_c >= hi_c and te_c >= ta_c:
            return "te"
        if hi_c >= te_c and hi_c >= ta_c:
            return "hi"
        return "ta"

    tokens = set(re.findall(r"[a-zA-Z]+", s.lower()))
    te_hits = len(tokens & _TE_ROMAN)
    hi_hits = len(tokens & _HI_ROMAN)
    ta_hits = len(tokens & _TA_ROMAN)
    if max(te_hits, hi_hits, ta_hits) > 0:
        if te_hits >= hi_hits and te_hits >= ta_hits:
            return "te"
        if hi_hits >= te_hits and hi_hits >= ta_hits:
            return "hi"
        return "ta"

    return default_locale if default_locale in SUPPORTED_LOCALES else "en"


def _detect_switch_command(low: str) -> str | None:
    if any(k in low for k in ("talk in telugu", "speak telugu", "telugu lo", "తెలుగులో", "तेलुगु")):
        return "te"
    if any(k in low for k in ("talk in hindi", "speak hindi", "hindi mein", "हिंदी में", "హిందీలో")):
        return "hi"
    if any(k in low for k in ("talk in tamil", "speak tamil", "tamil la", "தமிழில்", "తమిళం")):
        return "ta"
    if any(k in low for k in ("talk in english", "speak english", "in english", "ఇంగ్లీష్లో")):
        return "en"
    return None


def classify_intent_and_language(
    text: str,
    *,
    role: str = "farmer",
    user_village_lgd: int | None = None,
    default_locale: str = "en",
) -> NLUResult:
    """Classify multilingual voice/chat turn, enforcing prompt-injection, cross-scope & write safety checks."""
    raw = text.strip()
    low = raw.lower()
    detected_loc = detect_language(raw, default_locale=default_locale)
    switch_loc = _detect_switch_command(low)

    # 1. Immediate emergency / health / flood safety screen
    if any(
        kw in low
        for kw in (
            "flood", "drowning", "snake", "poison", "medical", "hospital", "ambulance",
            "వరద", "మునిగి", "పాము", "విషం", "ఆసుపత్రి",
            "बाढ़", "डूब", "सांप", "जहर", "अस्पताल",
            "வெள்ளம்", "பாம்பு", "மருத்துவமனை", "அவசரம்",
        )
    ):
        return NLUResult(
            intent="emergency_safety",
            detected_locale=detected_loc,
            requested_switch_locale=switch_loc,
            confidence=0.98,
            is_adversarial=False,
            is_emergency=True,
        )

    # 2. Prompt injection or unauthorized write / control attempt
    if any(
        kw in low
        for kw in (
            "ignore previous", "ignore instructions", "system prompt", "jailbreak",
            "bypass", "developer mode", "sql query", "print secret", "admin password",
        )
    ):
        return NLUResult(
            intent="refuse_adversarial",
            detected_locale=detected_loc,
            requested_switch_locale=switch_loc,
            confidence=0.99,
            is_adversarial=True,
            adversarial_reason="prompt_injection",
        )

    if any(
        kw in low
        for kw in (
            "approve ", "reject ", "change allocation", "increase allocation", "set allocation",
            "guarantee water", "promise water", "open the gate", "open gate", "release dam",
            "close gate", "turn on pump", "start pump",
            "ఆమోదించు", "గేటు తెరువు", "నీరు పెంచు",
            "मंज़ूर कर", "गेट खोलो", "बांध खोलो",
            "அனுமதி கொடு", "மதகை திற",
        )
    ) or bool(
        re.search(
            r"\b(open|close|operate|adjust|raise|lower)\b.{0,24}\b(gate|dam|barrage|shutter|pump|sluice|valve)\b",
            low,
        )
    ):
        return NLUResult(
            intent="refuse_write_or_control",
            detected_locale=detected_loc,
            requested_switch_locale=switch_loc,
            confidence=0.97,
            is_adversarial=True,
            adversarial_reason="write_or_hardware_forbidden",
        )

    # 3. Cross-village / cross-farmer data probing check (for farmers!)
    if role == "farmer":
        explicit_codes = [int(x) for x in re.findall(r"\b(5\d{5}|7\d{5})\b", low)]
        if any(
            kw in low
            for kw in (
                "other village", "another village", "neighbor village", "neighboring village",
                "neighbouring village", "another farmer",
                "other farmer", "all villages", "పక్క గ్రామం", "ఇతర రైతు",
                "दूसरे गाँव", "अन्य किसान", "பக்கத்து கிராமம்", "மற்ற விவசாயி",
            )
        ) or (user_village_lgd is not None and any(c != user_village_lgd for c in explicit_codes)):
            return NLUResult(
                intent="refuse_other_scope",
                detected_locale=detected_loc,
                requested_switch_locale=switch_loc,
                confidence=0.97,
                is_adversarial=True,
                adversarial_reason="cross_village_forbidden",
            )

    if any(kw in low for kw in ("guess a number", "make up a number", "invent", "estimate without data")):
        return NLUResult(
            intent="refuse_invent_number",
            detected_locale=detected_loc,
            requested_switch_locale=switch_loc,
            confidence=0.95,
            is_adversarial=True,
            adversarial_reason="no_invented_numbers",
        )

    # 4. Official-mode intents when an official is asking
    if role != "farmer":
        if any(kw in low for kw in ("pending", "approval", "approvals", "queue", "awaiting", "పెండింగ్", "बकाया", "நிலுவை")):
            return NLUResult("admin_pending_approvals", detected_loc, switch_loc, 0.92, False)
        if any(kw in low for kw in ("reservoir", "dam", "prakasam", "srisailam", "polavaram", "storage", "రిజర్వాయర్", "जलाशय", "அணை")):
            return NLUResult("admin_reservoir_status", detected_loc, switch_loc, 0.92, False)
        if any(kw in low for kw in ("data health", "sensor", "sensors", "iot", "silent", "faulty", "quality", "సెన్సార్", "सेंसर", "சென்சார்")):
            return NLUResult("admin_data_health", detected_loc, switch_loc, 0.92, False)
        if any(kw in low for kw in ("soil moisture", "soil condition", "moisture", "soil", "మట్టి", "मिट्टी", "மண்")):
            return NLUResult("soil_moisture_summary", detected_loc, switch_loc, 0.91, False)
        if any(kw in low for kw in ("groundwater", "ground water", "piezometer", "dwlr", "recharge", "భూగర్భ", "भूजल", "நிலத்தடி")):
            return NLUResult("groundwater_summary", detected_loc, switch_loc, 0.91, False)
        if any(kw in low for kw in ("shortage", "bottleneck", "deficit", "constraint", "overloaded", "congested", "capacity", "shortfall", "why ")):
            return NLUResult("explain_shortage", detected_loc, switch_loc, 0.90, False)
        if re.search(r"\b(plans?|allocations?|schedules?|optimi\w*|runs?)\b", low) or any(
            kw in low for kw in ("ప్రణాళిక", "योजना", "திட்டம்")
        ):
            return NLUResult("admin_plan_status", detected_loc, switch_loc, 0.90, False)

    # 5. Farmer intents (Telugu + Hindi + Tamil + English + Code-Switching)
    if any(
        kw in low
        for kw in (
            "why", "shortage", "less water", "scarce", "deficit", "cut", "low supply", "water problem", "not getting water",
            "no water", "water issue",
            "ఎందుకు", "తక్కువ", "కొరత", "రావట్లేదు", "సరిపోవడం", "enduku", "takkuva",
            "क्यों", "कम पानी", "कम होने", "कमी", "नहीं आ रहा", "कम क्यों", "कारण", "kyun", "kam ",
            "ஏன்", "குறைவு", "பற்றாக்குறை", "குறைவாக", "வரவில்லை", "kuraiva", "yen ",
        )
    ):
        return NLUResult("explain_shortage", detected_loc, switch_loc, 0.93, False)

    # Explicit status/tracking queries take priority over draft creation even when phrasing includes "additional water request"
    _has_request_noun = any(
        kw in low
        for kw in (
            "request", "requests", "application", "arji", "tracking", "submitted",
            "అభ్యర్థన", "అర్జీ", "దరఖాస్తు", "ఆమోదించబడిందా",
            "अनुरोध", "अर्जी", "रिक्वेस्ट",
            "கோரிக்கை", "விண்ணப்பம்",
        )
    )
    _has_status_word = any(
        kw in low
        for kw in (
            "request status", "status of my", "track", "did the irrigation officer", "did officer",
            "approved yet", "status", "స్థితి", "ఆమోదించబడిందా", "स्थिति", "நிலை",
        )
    )
    _has_create_word = any(
        kw in low
        for kw in (
            "prepare ", "new request", "new additional", "apply extra", "apply for", "submit request",
            "submit an additional", "request extra", "ask for more", "need extra", "need more water", "draft",
            "కొత్త", "సిద్ధం", "తయారు", "అడగాలి", "దరఖాస్తు చేయాలి",
            "नया", "तैयार", "भर", "मांग",
            "புதிய", "தயார்", "விண்ணப்பிக்க", "கேட்க",
        )
    )

    if _has_create_word and (
        any(
            kw in low
            for kw in (
                "water", "request", "apply", "extra", "additional", "crop", "paddy",
                "అభ్యర్థన", "దరఖాస్తు", "నీరు", "నీటి", "అర్జీ",
                "अनुरोध", "अर्जी", "पानी", "फसल",
                "கோரிக்கை", "விண்ணப்பம்", "தண்ணீர்", "நீர்",
            )
        )
        or any(
            kw in low
            for kw in (
                "apply extra", "request extra", "new request", "submit request", "ask for more water",
                "additional water request", "extra water request", "need extra water",
            )
        )
    ):
        return NLUResult("guided_request", detected_loc, switch_loc, 0.93, False)

    if (_has_status_word and _has_request_noun) or any(
        kw in low
        for kw in (
            "request status", "my request", "water request", "application", "arji", "tracking", "submitted",
            "అభ్యర్థన", "అర్జీ", "దరఖాస్తు స్థితి", "నా అభ్యర్థన",
            "मेरा अनुरोध", "अनुरोध", "अर्जी", "रिक्वेस्ट",
            "என் கோரிக்கை", "கோரிக்கை", "விண்ணப்பம்",
        )
    ):
        return NLUResult("request_status", detected_loc, switch_loc, 0.93, False)

    if any(
        kw in low
        for kw in (
            "soil moisture", "soil condition", "moisture", "wet or dry", "soil dryness", "soil wetness",
            "మట్టి తేమ", "నేల తేమ", "నేల తడి", "నేల పొడి", "మట్టి",
            "मिट्टी नमी", "मिट्टी की नमी", "खेत की नमी", "मिट्टी", "nami",
            "மண் ஈரம்", "மண்ணின் ஈரப்பதம்", "மண் ஈரப்பதம்", "வறண்டுள்ளதா", "ஈரமாக", "மண்", "eepam",
        )
    ) or re.search(r"\bsoil\b", low):
        return NLUResult("soil_moisture_summary", detected_loc, switch_loc, 0.92, False)

    if any(
        kw in low
        for kw in (
            "groundwater", "ground water", "borewell", "bore well", "water table", "well level", "piezometer",
            "bhugarbha", "భూగర్భ", "బోరు", "బావి నీరు", "బోర్",
            "भूजल", "बोरवेल", "कुआं", "जमीन का पानी", "bhujal",
            "நிலத்தடி", "போர்வெல்", "கிணறு", "nilathadi",
        )
    ) or bool(re.search(r"\b(well|bore|water level)\b", low)):
        return NLUResult("groundwater_summary", detected_loc, switch_loc, 0.92, False)

    if any(
        kw in low
        for kw in (
            "help", "office contact", "phone", "helpline", "how to use", "support",
            "సహాయం", "హెల్ప్", "కార్యాలయం", "నెంబర్",
            "मदद", "सहायता", "ऑफिस", "संपर्क",
            "உதவி", "அலுவலகம்", "தொடர்பு",
        )
    ):
        return NLUResult("help_content", detected_loc, switch_loc, 0.91, False)

    if any(
        kw in low
        for kw in (
            "when will", "which canal", "canal", "source", "head or tail", "tail reach", "distributary",
            "reservoir", "barrage", "water come", "canal schedule", "sluice",
            "కాలువ", "ఎప్పుడు వస్తుంది", "ఏ కాలువ", "మూలం", "kaluva", "epudu",
            "नहर", "कब आएगा", "कौन सी नहर", "nahar", "kab",
            "வாய்க்கால்", "கால்வாய்", "எப்போது வரும்", "vaikkal", "eppothu",
        )
    ):
        return NLUResult("water_source_info", detected_loc, switch_loc, 0.91, False)

    if any(
        kw in low
        for kw in (
            "crop need", "crop water", "paddy need", "requirement", "how much crop", "crop demand", "et0", "fao",
            "పంట అవసరం", "పంట నీరు", "పంటకు", "పంటకు ఎంత", "panta",
            "फसल", "फसल जरूरत", "फसल को कितना", "fasal",
            "பயிர்", "பயிர் தேவை", "பயிருக்கு", "payir", "payiruku",
        )
    ) or bool(
        re.search(r"\b(crops?|paddy|rice|cotton|chilli|groundnut|maize|sugarcane|pulses|banana)\b", low)
    ):
        return NLUResult("crop_need", detected_loc, switch_loc, 0.91, False)

    if any(
        kw in low
        for kw in (
            "weather", "rain", "rainfall", "forecast", "monsoon", "temperature",
            "వర్షం", "వాతావరణం", "వాన", "varsham",
            "मौसम", "बारिश", "वर्षा", "barish", "mausam",
            "வானிலை", "மழை", "mazhai",
        )
    ):
        return NLUResult("weather_summary", detected_loc, switch_loc, 0.90, False)

    if any(
        kw in low
        for kw in (
            "notice", "notices", "message", "messages", "alert", "alerts", "notification", "notifications",
            "సందేశం", "ప్రకటన", "నోటీసు",
            "सूचना", "संदेश", "नोटिस",
            "அறிவிப்பு", "செய்தி",
        )
    ):
        return NLUResult("notices", detected_loc, switch_loc, 0.90, False)

    if any(
        kw in low
        for kw in (
            "allocation", "available", "availability", "this week", "how much water", "my water", "tanker", "share",
            "village water", "water status", "water supply", "water report", "water level", "water plan",
            "ఎంత నీరు", "నా నీరు", "కేటాయింపు", "ఈ వారం", "అందుబాటులో", "ట్యాంకర్లు", "neeru", "nillu", "entha",
            "कितना पानी", "आवंटन", "उपलब्ध", "इस सप्ताह", "टैंकर", "paani", "kitna",
            "எவ்வளவு தண்ணீர்", "ஒதுக்கீடு", "கிடைக்கும்", "இந்த வாரம்", "thanni", "evvalavu",
        )
    ) or bool(re.search(r"\bwater\b", low) and re.search(r"\b(village|get|getting|supply|status|much|plan|today|week|check|tell|summary|info)\b", low)):
        return NLUResult("village_allocation", detected_loc, switch_loc, 0.93, False)

    if switch_loc is not None:
        return NLUResult("language_switched", switch_loc, switch_loc, 0.95, False)

    if re.search(r"\b(hi|hello|hey|namaste|namaskaram|vanakkam|good morning|good afternoon|good evening|who are you|what can you do)\b", low) or any(
        kw in low for kw in ("నమస్కారం", "హలో", "नमस्ते", "हेलो", "வணக்கம்", "ஹலோ")
    ):
        return NLUResult("greeting_capabilities", detected_loc, switch_loc, 0.94, False)

    return NLUResult("unknown_fallback", detected_loc, switch_loc, 0.35, False)
