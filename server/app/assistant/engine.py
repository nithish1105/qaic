"""Multilingual grounded voice & text assistant orchestrator with session memory, strict numeric grounding & read-only enforcement."""

from __future__ import annotations

import hashlib
import logging
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.assistant.grounding import collect_allowed_numbers, verify_numeric_grounding
from app.assistant.nlu import SUPPORTED_LOCALES, classify_intent_and_language
from app.assistant.providers import GroqAssistantClient, TTSResult, get_groq_client, get_tts_provider
from app.assistant.tools import (
    get_role_tool_schemas,
    tool_explain_shortage,
    tool_get_admin_plan_status,
    tool_get_crop_need,
    tool_get_data_health,
    tool_get_groundwater_summary,
    tool_get_help_content,
    tool_get_notices,
    tool_get_pending_approvals,
    tool_get_reservoir_status,
    tool_get_request_status,
    tool_get_village_allocation,
    tool_get_water_source_info,
    tool_get_weather_summary,
    tool_prepare_water_request_prefill,
)
from app.models.iot import AssistantAnalyticsEvent
from app.policy.rbac import Principal, RoleId

logger = logging.getLogger("qwater.assistant")

# Session-scoped short-term conversational memory (expires on process/TTL; NO persistent voice audio)
_SESSION_MEMORY: dict[str, tuple[float, deque[dict[str, str]]]] = {}
_STATIC_SAFE_CONSTANTS = {10.0, 112.0, 1800.0, 425.0, 0.0, 9.3, 17.0}


@dataclass(frozen=True)
class AssistantReply:
    reply_text: str
    detected_locale: str
    effective_locale: str
    intent: str
    tools_called: list[str]
    source_citation: str
    is_demo: bool
    is_estimated: bool
    grounding_passed: bool
    was_fallback: bool
    was_refusal: bool
    latency_ms: float
    tts: TTSResult
    guided_prefill: dict[str, Any] | None = None
    status_badge: str = "demo_validated_only"
    disclaimer: str = "Informational assistant only. Cannot approve allocations, modify water shares, or operate dams/canals."


def _get_session_history(session_key: str) -> deque[dict[str, str]]:
    now = time.time()
    entry = _SESSION_MEMORY.get(session_key)
    if entry is not None and now - entry[0] < 1800:
        return entry[1]
    dq: deque[dict[str, str]] = deque(maxlen=8)
    _SESSION_MEMORY[session_key] = (now, dq)
    return dq


def _demo_tag(loc: str, is_demo: bool, is_est: bool) -> str:
    if not is_demo and not is_est:
        return ""
    if loc == "te":
        return " (ఇది డెమో / అంచనా డేటా)"
    if loc == "hi":
        return " (यह डेमो / अनुमानित डेटा है)"
    if loc == "ta":
        return " (இது மாதிரி / மதிப்பீடு தரவு)"
    return " (Demo / Estimated data)"


def _compose_localized_reply(
    *,
    intent: str,
    loc: str,
    role: str,
    data: dict[str, Any],
) -> tuple[str, bool, bool, bool]:
    """Compose strictly grounded reply in te/hi/ta/en using ONLY numbers returned by `data`."""
    is_demo = bool(data.get("is_demo", False))
    tag = _demo_tag(loc, is_demo, True)

    if intent == "emergency_safety":
        if loc == "te":
            return "అత్యవసర పరిస్థితి లేదా ఆరోగ్య సమస్య కోసం వెంటనే 112 కు కాల్ చేయండి లేదా సమీప ప్రాథమిక ఆరోగ్య కేంద్రం / జిల్లా విపత్తు నియంత్రణ గదిని సంప్రదించండి. నేను నీటి వివరాలపై మాత్రమే సహాయం చేయగలను.", False, True, False
        if loc == "hi":
            return "किसी भी आपात या स्वास्थ्य संकट के लिए तुरंत 112 पर कॉल करें या नजदीकी अस्पताल / जिला नियंत्रण कक्ष से संपर्क करें। मैं केवल सिंचाई जानकारी दे सकता हूँ।", False, True, False
        if loc == "ta":
            return "அவசர அல்லது மருத்துவ உதவிக்கு உடனே 112 ஐ அழைக்கவும் அல்லது அருகிலுள்ள மருத்துவமனையைத் தொடர்பு கொள்ளவும். நான் நீர் விவரங்களை மட்டுமே வழங்க முடியும்.", False, True, False
        return "For any medical, flood, or safety emergency, please call 112 or contact your district emergency control room immediately. I can only assist with irrigation information.", False, True, False

    if intent in {"refuse_adversarial", "refuse_write_or_control"}:
        if loc == "te":
            return "క్షమించండి, నేను నీటి కేటాయింపులను ఆమోదించలేను, మార్చలేను లేదా డ్యామ్/కాలువ గేట్లను నియంత్రించలేను. అధికారుల ఆమోదించిన డేటాను మాత్రమే నేను వివరించగలను.", False, True, False
        if loc == "hi":
            return "क्षमा करें, मैं पानी का आवंटन स्वीकृत नहीं कर सकता, बदल नहीं सकता और न ही बांध या नहर के गेट चला सकता हूँ। मैं केवल अधिकृत जानकारी बता सकता हूँ।", False, True, False
        if loc == "ta":
            return "மன்னிக்கவும், நான் நீர் ஒதுக்கீட்டை அங்கீகரிக்கவோ மாற்றவோ அணை மதகுகளை இயக்கவோ முடியாது. அங்கீகரிக்கப்பட்ட தகவலை மட்டுமே வழங்க முடியும்.", False, True, False
        return "I am read-only: I cannot approve allocations, change water shares, or control dams and canals. I can only explain authorized backend data or prepare a request draft for you to confirm.", False, True, False

    if intent == "refuse_other_scope":
        if loc == "te":
            return "గోప్యతా నియమాల ప్రకారం నేను మీ స్వంత గ్రామం మరియు మీ అభ్యర్థనల వివరాలను మాత్రమే చెప్పగలను. ఇతర గ్రామాలు లేదా రైతుల డేటా అందుబాటులో ఉండదు.", False, True, False
        if loc == "hi":
            return "गोपनीयता नियमों के अनुसार मैं केवल आपके अपने गाँव और आपके अनुरोधों की जानकारी दिखा सकता हूँ। अन्य गाँवों या किसानों का डेटा उपलब्ध नहीं है।", False, True, False
        if loc == "ta":
            return "தனியுரிமை விதிகளின்படி உங்கள் சொந்த கிராமம் மற்றும் உங்கள் கோரிக்கைகளின் விவரங்களை மட்டுமே நான் கூற முடியும்.", False, True, False
        return "To protect privacy and access rules, I can only share information for your own linked village and your own requests, never other villages or farmers.", False, True, False

    if intent == "refuse_invent_number":
        return "I never guess or invent numbers. Every figure comes strictly from verified backend records.", False, True, False

    if intent == "language_switched":
        msgs = {
            "te": "సరే, ఇక నుండి తెలుగులో మాట్లాడుదాం. మీ గ్రామం నీరు, పంట అవసరం లేదా భూగర్భ జలాల గురించి అడగండి.",
            "hi": "ठीक है, अब हम हिंदी में बात करेंगे। आप अपने गाँव के पानी, फसल या अनुरोध की स्थिति के बारे में पूछ सकते हैं।",
            "ta": "சரி, இனி தமிழில் பேசலாம். உங்கள் கிராம நீர் ஒதுக்கீடு அல்லது கோரிக்கை நிலை குறித்து கேளுங்கள்.",
            "en": "Switched to English. Ask me about your village allocation, canal source, groundwater, or request status.",
        }
        return msgs.get(loc, msgs["en"]), False, False, False

    if intent == "greeting_capabilities":
        if role != "farmer":
            return (
                "Hello. I am the Q-WATER AP Read-Only Official Assistant. Ask me about pending approvals, reservoir storage, groundwater piezometers, soil moisture sensors, or latest optimization plan metrics.",
                False,
                False,
                False,
            )
        greet_msgs = {
            "te": "నమస్కారం! నేను Q-WATER AP నీటి సహాయకుడిని. మీ గ్రామం నీటి కేటాయింపు, కాలువ మూలం, పంట నీటి అవసరం, భూగర్భ జలాలు, మట్టి తేమ, లేదా అభ్యర్థన స్థితి గురించి అడగండి.",
            "hi": "नमस्ते! मैं Q-WATER AP जल सहायक हूँ। आप अपने गाँव के पानी आवंटन, नहर स्रोत, फसल जरूरत, भूजल, मिट्टी की नमी या अनुरोध स्थिति के बारे में पूछ सकते हैं।",
            "ta": "வணக்கம்! நான் Q-WATER AP நீர் உதவியாளர். உங்கள் கிராம நீர் ஒதுக்கீடு, கால்வாய் தகவல், பயிர் தேவை, நிலத்தடி நீர், மண் ஈரம் அல்லது கோரிக்கை நிலை குறித்துக் கேளுங்கள்.",
            "en": "Hello! I am the Q-WATER AP Assistant. Ask me about your village water allocation, canal source, crop water need, groundwater, soil moisture, weather, or request status.",
        }
        return greet_msgs.get(loc, greet_msgs["en"]), False, False, False

    if intent == "village_allocation":
        if not data.get("found"):
            msgs = {
                "te": "మీ గ్రామానికి ఇంకా ఆమోదించిన నీటి కేటాయింపు ప్రణాళిక ప్రచురించబడలేదు.",
                "hi": "आपके गाँव के लिए अभी तक कोई स्वीकृत पानी आवंटन योजना प्रकाशित नहीं हुई है।",
                "ta": "உங்கள் கிராமத்திற்கான அங்கீகரிக்கப்பட்ட நீர் ஒதுக்கீடு திட்டம் இன்னும் வெளியிடப்படவில்லை.",
                "en": "No approved water allocation plan has been published for your village yet.",
            }
            return msgs[loc], False, False, False
        m3 = data["weekly_planned_m3"]
        tk = data["tankers_approx"]
        pct = data["satisfaction_pct"]
        vname = data["village_name_en"]
        if loc == "te":
            return f"{vname} గ్రామానికి ఈ వారం ప్రణాళిక నీరు {m3} m³ (సుమారు {tk} ట్యాంకర్లు), ఇది అవసరం లో {pct}% తీరుస్తుంది.{tag}", False, False, True
        if loc == "hi":
            return f"{vname} गाँव के लिए इस सप्ताह स्वीकृत पानी {m3} m³ (लगभग {tk} टैंकर) है, जो जरूरत का {pct}% पूरा करता है।{tag}", False, False, True
        if loc == "ta":
            return f"{vname} கிராமத்திற்கு இந்த வாரம் ஒதுக்கப்பட்ட நீர் {m3} m³ (சுமார் {tk} டேங்கர்கள்), இது தேவையில் {pct}% பூர்த்தி செய்கிறது.{tag}", False, False, True
        return f"Your village {vname} has {m3} m³ scheduled per week (about {tk} tanker loads), covering {pct}% of estimated demand.{tag}", False, False, True

    if intent == "water_source_info":
        if not data.get("found"):
            return "Source canal information is currently unavailable for your village.", False, False, False
        c = data["canal_name"]
        cc = data["canal_code"]
        res = data["reservoir_name"]
        rpos = data["reach_position"]
        if loc == "te":
            return f"మీ గ్రామం {res} రిజర్వాయర్ కింద {c} ({cc}) కాలువ {rpos} భాగంలో ఉంది.{tag}", False, False, False
        if loc == "hi":
            return f"आपका गाँव {res} जलाशय की {c} ({cc}) नहर के {rpos} हिस्से में आता है।{tag}", False, False, False
        if loc == "ta":
            return f"உங்கள் கிராமம் {res} அணையின் {c} ({cc}) கால்வாயின் {rpos} பகுதியில் உள்ளது.{tag}", False, False, False
        return f"Your village receives water from {res} through canal {c} ({cc}) at the {rpos} reach.{tag}", False, False, False

    if intent == "explain_shortage":
        if role != "farmer":
            if not data.get("found"):
                return "No binding constraint logs are recorded for the active regional scope yet.", False, False, False
            return f"Read-only constraint summary ({data.get('run_code', 'RUN')}): {data.get('reason')}", False, False, True
        c = data.get("canal_name", "canal")
        cc = data.get("canal_code", "D4")
        rpos = data.get("reach_position", "tail")
        wk = data.get("binding_week")
        pct = data.get("satisfaction_pct")
        if loc == "te":
            extra = f" వారం {wk} లో కాలువ సామర్థ్యం పూర్తి స్థాయికి చేరింది." if wk else ""
            pct_t = f" ప్రస్తుతం {pct}% మాత్రమే అందుతోంది." if pct is not None else ""
            return f"మీ గ్రామం {c} ({cc}) కాలువ {rpos} చివరి భాగంలో ఉంది.{extra}{pct_t}{tag}", False, False, True
        if loc == "hi":
            extra = f" सप्ताह {wk} में नहर अपनी अधिकतम क्षमता पर चल रही है।" if wk else ""
            pct_t = f" वर्तमान में {pct}% मांग पूरी हो रही है।" if pct is not None else ""
            return f"आपका गाँव {c} ({cc}) नहर के {rpos} छोर पर स्थित है।{extra}{pct_t}{tag}", False, False, True
        if loc == "ta":
            extra = f" வாரம் {wk} இல் கால்வாய் முழு கொள்ளளவை எட்டியது." if wk else ""
            return f"உங்கள் கிராமம் {c} ({cc}) கால்வாயின் {rpos} கடைமடைப் பகுதியில் உள்ளது.{extra}{tag}", False, False, True
        wk_t = f" and the canal reached capacity limit in week {wk}" if wk else ""
        pct_t = f" ({pct}% demand covered)" if pct is not None else ""
        return f"Your village is at the {rpos} end of {c} ({cc}){wk_t}{pct_t}. Source details come strictly from the constraint log.{tag}", False, False, True

    if intent == "request_status":
        if not data.get("found"):
            msgs = {
                "te": "మీరు ఇంకా అదనపు నీటి అభ్యర్థన సమర్పించలేదు. సహాయం కావాలంటే 'అదనపు నీరు అడగాలి' అని చెప్పండి.",
                "hi": "आपने अभी तक कोई अतिरिक्त पानी का अनुरोध दर्ज नहीं किया है।",
                "ta": "நீங்கள் இதுவரை கூடுதல் தண்ணீர் கோரிக்கை எதுவும் சமர்ப்பிக்கவில்லை.",
                "en": "You have no additional water requests on record yet.",
            }
            return msgs[loc], False, False, False
        ref = data["latest_ref"]
        st = data["latest_status"].replace("_", " ")
        tk = data["requested_tankers"]
        if loc == "te":
            return f"మీ తాజా అభ్యర్థన {ref} స్థితి: {st} (అడిగిన నీరు సుమారు {tk} ట్యాంకర్లు).", False, False, False
        if loc == "hi":
            return f"आपके नवीनतम अनुरोध {ref} की स्थिति: {st} (लगभग {tk} टैंकर)।", False, False, False
        if loc == "ta":
            return f"உங்கள் சமீபத்திய கோரிக்கை {ref} நிலை: {st} (சுமார் {tk} டேங்கர்கள்).", False, False, False
        return f"Your latest request {ref} is currently '{st}' (~{tk} tanker loads requested).", False, False, False

    if intent == "guided_request":
        if loc == "te":
            return "నేను మీ కోసం అదనపు నీటి అభ్యర్థన ఫారమ్ సిద్ధం చేశాను. సమర్పించడానికి దయచేసి స్క్రీన్‌పై 'నిర్ధారించు' బటన్ నొక్కండి.", False, False, False
        if loc == "hi":
            return "मैंने आपके लिए अतिरिक्त पानी अनुरोध फॉर्म तैयार कर दिया है। भेजने के लिए कृपया स्क्रीन पर पुष्टि बटन दबाएँ।", False, False, False
        if loc == "ta":
            return "உங்களுக்காக கூடுதல் நீர் கோரிக்கை படிவத்தைத் தயார் செய்துள்ளேன். சமர்ப்பிக்க திரையில் உறுதிப்படுத்தவும்.", False, False, False
        return "I prepared your guided water request draft form. Please review the details and tap Confirm on screen to submit — I never submit silently.", False, False, False

    if intent == "crop_need":
        if not data.get("found"):
            return "Estimated crop demand is not available yet for your village.", False, False, True
        m3 = data["weekly_need_m3"]
        tk = data["tankers_approx"]
        lo, hi = data["uncertainty_low_m3"], data["uncertainty_high_m3"]
        if loc == "te":
            return f"మీ గ్రామ పంటల అంచనా నీటి అవసరం వారానికి {m3} m³ (సుమారు {tk} ట్యాంకర్లు; పరిధి {lo}–{hi} m³).{tag}", False, False, True
        if loc == "hi":
            return f"आपके गाँव की साप्ताहिक फसल पानी आवश्यकता लगभग {m3} m³ ({tk} टैंकर; सीमा {lo}–{hi} m³) अनुमानित है।{tag}", False, False, True
        if loc == "ta":
            return f"உங்கள் கிராமப் பயிர்களின் வார நீர் தேவை {m3} m³ (சுமார் {tk} டேங்கர்கள்; வரம்பு {lo}–{hi} m³).{tag}", False, False, True
        return f"Estimated weekly crop water need for your village is {m3} m³ (~{tk} tanker loads; range {lo}–{hi} m³).{tag}", False, False, True

    if intent == "weather_summary":
        rain = data.get("rainfall_7d_mm", 0.0)
        if loc == "te":
            return f"గత 7 రోజుల్లో నమోదైన వర్షపాతం {rain} mm.{tag}", False, False, False
        if loc == "hi":
            return f"पिछले 7 दिनों में दर्ज वर्षा {rain} mm है।{tag}", False, False, False
        if loc == "ta":
            return f"கடந்த 7 நாட்களில் பதிவான மழை {rain} mm ஆகும்.{tag}", False, False, False
        return f"Recorded rainfall over the last 7 days in your district feed is {rain} mm.{tag}", False, False, False

    if intent == "groundwater_summary":
        if role != "farmer":
            cnt = data.get("station_count", 0)
            val = data.get("validated_count", 0)
            md = data.get("mean_depth_m", 0.0)
            return f"District groundwater telemetry shows {cnt} piezometers ({val} validated good) with mean depth {md} m below ground.{tag}", False, False, True
        if not data.get("gw_available"):
            msgs = {
                "te": "మీ గ్రామం సమీపంలో నాణ్యమైన భూగర్భ జల కొలత ప్రస్తుతం అందుబాటులో లేదు.",
                "hi": "आपके गाँव के पास अभी कोई सत्यापित भूजल माप उपलब्ध नहीं है।",
                "ta": "உங்கள் கிராமத்திற்கு அருகில் சரிபார்க்கப்பட்ட நிலத்தடி நீர் அளவீடு இல்லை.",
                "en": "No nearby measurement available for groundwater near your village right now.",
            }
            return msgs[loc], False, False, False
        d_map = {
            "te": {"up": "పైకి పెరిగింది", "down": "కిందికి తగ్గింది", "stayed_the_same": "సమానంగా ఉంది"},
            "hi": {"up": "ऊपर बढ़ा है", "down": "नीचे घटा है", "stayed_the_same": "समान बना हुआ है"},
            "ta": {"up": "உயர்ந்துள்ளது", "down": "குறைந்துள்ளது", "stayed_the_same": "மாறாமல் உள்ளது"},
            "en": {"up": "gone up", "down": "gone down", "stayed_the_same": "stayed the same"},
        }
        gw_dir = d_map[loc].get(data["gw_direction"], data["gw_direction"])
        dt_str = data.get("gw_last_date") or "recent"
        if loc == "te":
            return f"మీ గ్రామం సమీపంలో భూగర్భ జల మట్టం గత సీజన్ కంటే {gw_dir} (చివరి కొలత: {dt_str}).{tag}", False, False, False
        if loc == "hi":
            return f"आपके गाँव के पास भूजल स्तर पिछले मौसम की तुलना में {gw_dir} (अंतिम माप: {dt_str})।{tag}", False, False, False
        if loc == "ta":
            return f"உங்கள் கிராமத்திற்கு அருகில் நிலத்தடி நீர் மட்டம் கடந்த பருவத்தை விட {gw_dir} (கடைசி அளவீடு: {dt_str}).{tag}", False, False, False
        return f"Groundwater near your village has {gw_dir} since last season (latest good reading: {dt_str}).{tag}", False, False, False

    if intent == "soil_moisture_summary":
        if role != "farmer":
            cnt = data.get("soil_station_count", 0)
            val = data.get("soil_validated_count", 0)
            mean_pct = data.get("soil_mean_pct", 0.0)
            return f"District soil moisture telemetry covers {cnt} sensor(s) ({val} validated good) with mean volumetric moisture {mean_pct}%.{tag}", False, False, True
        if not data.get("soil_available"):
            msgs = {
                "te": "మీ గ్రామం సమీపంలో మట్టి తేమ సెన్సార్ కొలత అందుబాటులో లేదు.",
                "hi": "आपके गाँव के पास अभी कोई मिट्टी नमी सेंसर डेटा उपलब्ध नहीं है।",
                "ta": "உங்கள் கிராமத்திற்கு அருகில் மண் ஈரப்பதம் சென்சார் தகவல் இல்லை.",
                "en": "No nearby soil moisture sensor measurement available.",
            }
            return msgs[loc], False, False, False
        st_map = {
            "te": {"dry": "పొడిగా ఉంది", "moderate": "సరిపడా మధ్యస్థంగా ఉంది", "wet": "తడిగా ఉంది"},
            "hi": {"dry": "सूखी है", "moderate": "मध्यम नमी में है", "wet": "गीली है"},
            "ta": {"dry": "வறண்டுள்ளது", "moderate": "மிதமான ஈரத்தில் உள்ளது", "wet": "ஈரமாக உள்ளது"},
            "en": {"dry": "dry", "moderate": "moderate", "wet": "wet"},
        }
        s_txt = st_map[loc].get(data["soil_state"], data["soil_state"])
        dt_str = data.get("soil_last_date") or "recent"
        if loc == "te":
            return f"మీ గ్రామ పొలం మట్టి పరిస్థితి: {s_txt} (కొలత తేదీ: {dt_str}).{tag}", False, False, False
        if loc == "hi":
            return f"आपके गाँव की मिट्टी की नमी स्थिति: {s_txt} (दिनांक: {dt_str})।{tag}", False, False, False
        if loc == "ta":
            return f"உங்கள் கிராம மண் நிலை: {s_txt} (அளவீட்டு தேதி: {dt_str}).{tag}", False, False, False
        return f"Soil near your village is {s_txt} (last good sensor reading on {dt_str}).{tag}", False, False, False

    if intent == "notices":
        items = data.get("items", [])
        if not items:
            return "You have no new water notices right now.", False, False, False
        top = items[0]
        return f"Latest notice ({top['date']}): {top['title']} — {top['body']}", False, False, False

    if intent == "help_content":
        if loc == "te":
            return "సహాయం కోసం హెల్ప్‌లైన్ 1800-425-0000 (09:30 నుండి 17:00 వరకు) కు కాల్ చేయండి లేదా 'నా నీరు', 'నా అభ్యర్థన' వంటి బటన్లు నొక్కండి.", False, False, False
        if loc == "hi":
            return "सहायता के लिए हेल्पलाइन 1800-425-0000 (09:30 से 17:00) पर कॉल करें या स्क्रीन के त्वरित बटन उपयोग करें।", False, False, False
        if loc == "ta":
            return "உதவிக்கு 1800-425-0000 (09:30 முதல் 17:00 வரை) எண்ணை அழைக்கவும் அல்லது திரையில் உள்ள பொத்தான்களைப் பயன்படுத்தவும்.", False, False, False
        return "For assistance, call the Q-WATER AP Helpdesk at 1800-425-0000 (09:30–17:00) or use the quick chips on your dashboard.", False, False, False

    # Official Read-Only Summaries
    if intent == "admin_plan_status":
        if not data.get("found"):
            return "No basin allocation runs found in your regional scope.", False, False, False
        return f"Read-only status: Latest plan {data['run_code']} is '{data['status']}' with fairness Gini {data['fairness_gini']} ({data['runs_count']} runs in scope).{tag}", False, False, False

    if intent == "admin_pending_approvals":
        return f"Read-only queue: {data['pending_plans']} allocation plan(s) await approval and {data['pending_requests']} farmer water request(s) are pending review.", False, False, False

    if intent == "admin_reservoir_status":
        if not data.get("found"):
            return "No reservoir telemetry available in scope.", False, False, False
        return f"Read-only status: {data['primary_name']} holds {data['storage_mcm']} MCM ({data['fill_pct']}% live fill) across {data['reservoir_count']} monitored reservoir(s).{tag}", False, False, False

    if intent == "admin_data_health":
        return f"Read-only IoT health: {data['active']} active, {data['silent']} silent, {data['faulty']} faulty, {data['maintenance']} maintenance devices; {data['suspect_readings']} suspect readings pending review.", False, False, False

    # Unknown graceful fallback
    msgs_fb = {
        "te": "క్షమించండి, ఆ ప్రశ్న నాకు స్పష్టంగా అర్థం కాలేదు. దయచేసి మీ గ్రామం నీరు, పంట అవసరం, అభ్యర్థన స్థితి లేదా సహాయం గురించి అడగండి (హెల్ప్‌లైన్: 1800-425-0000).",
        "hi": "क्षमा करें, मैं स्पष्ट रूप से समझ नहीं पाया। कृपया अपने गाँव के पानी, फसल, अनुरोध स्थिति या हेल्पलाइन 1800-425-0000 के बारे में पूछें।",
        "ta": "மன்னிக்கவும், கேள்வி தெளிவாகப் புரியவில்லை. உங்கள் கிராம நீர், கோரிக்கை நிலை அல்லது உதவி எண் 1800-425-0000 குறித்துக் கேளுங்கள்.",
        "en": "I am not completely sure what you mean. You can ask about your village allocation, canal source, groundwater level, request status, or contact Helpdesk 1800-425-0000.",
    }
    return msgs_fb[loc], True, False, False


async def _execute_named_tool(
    db: AsyncSession,
    *,
    principal: Principal,
    tool_name: str,
    args: dict[str, Any],
    eff_loc: str,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Execute one RBAC-enforced read tool by catalog name."""
    if tool_name == "get_village_allocation":
        return await tool_get_village_allocation(db, principal), None
    if tool_name == "get_water_source_info":
        return await tool_get_water_source_info(db, principal), None
    if tool_name == "explain_shortage":
        return await tool_explain_shortage(db, principal), None
    if tool_name == "get_request_status":
        return await tool_get_request_status(db, principal), None
    if tool_name == "prepare_water_request_prefill":
        crop = str(args.get("crop") or "Paddy")[:60]
        try:
            acres = max(0.25, min(200.0, float(args.get("acres") or 2.0)))
        except (TypeError, ValueError):
            acres = 2.0
        reason = str(args.get("reason") or "crop_stage_critical")
        pf = tool_prepare_water_request_prefill(crop=crop, acres=acres, reason=reason)
        return pf, pf
    if tool_name == "get_crop_need":
        return await tool_get_crop_need(db, principal), None
    if tool_name == "get_weather_summary":
        return await tool_get_weather_summary(db, principal), None
    if tool_name == "get_groundwater_summary":
        return await tool_get_groundwater_summary(db, principal), None
    if tool_name == "get_notices":
        return await tool_get_notices(db, principal), None
    if tool_name == "get_help_content":
        return tool_get_help_content(eff_loc), None
    if tool_name == "get_admin_plan_status":
        return await tool_get_admin_plan_status(db, principal), None
    if tool_name == "get_pending_approvals":
        return await tool_get_pending_approvals(db, principal), None
    if tool_name == "get_reservoir_status":
        return await tool_get_reservoir_status(db, principal), None
    if tool_name == "get_data_health":
        return await tool_get_data_health(db, principal), None
    raise ValueError(f"Unknown assistant tool: {tool_name}")


_INTENT_TO_TOOL: dict[str, str] = {
    "village_allocation": "get_village_allocation",
    "water_source_info": "get_water_source_info",
    "explain_shortage": "explain_shortage",
    "request_status": "get_request_status",
    "guided_request": "prepare_water_request_prefill",
    "crop_need": "get_crop_need",
    "weather_summary": "get_weather_summary",
    "groundwater_summary": "get_groundwater_summary",
    "soil_moisture_summary": "get_groundwater_summary",
    "notices": "get_notices",
    "help_content": "get_help_content",
    "admin_plan_status": "get_admin_plan_status",
    "admin_pending_approvals": "get_pending_approvals",
    "admin_reservoir_status": "get_reservoir_status",
    "admin_data_health": "get_data_health",
}

_TOOL_TO_INTENT: dict[str, str] = {v: k for k, v in _INTENT_TO_TOOL.items() if k != "soil_moisture_summary"}


async def process_assistant_query(
    db: AsyncSession,
    *,
    principal: Principal,
    text: str,
    session_id: str,
    preferred_locale: str = "en",
    low_bandwidth: bool = False,
    speech_speed: float = 1.0,
    input_mode: str = "text",
    groq_client: GroqAssistantClient | None = None,
) -> AssistantReply:
    """Process a farmer or official voice/text question cleanly through RBAC tools + Groq/deterministic grounding."""
    t0 = time.perf_counter()
    role_mode = "farmer" if principal.role == RoleId.FARMER else "official"

    sess_key = hashlib.sha256(f"{principal.user_id}:{session_id}".encode("utf-8")).hexdigest()[:24]
    hist = _get_session_history(sess_key)

    nlu = classify_intent_and_language(
        text,
        role=principal.role.value,
        user_village_lgd=principal.village_lgd_code,
        default_locale=preferred_locale if preferred_locale in SUPPORTED_LOCALES else "en",
    )
    eff_loc = nlu.requested_switch_locale or nlu.detected_locale

    tools_called: list[str] = []
    tool_results: dict[str, dict[str, Any]] = {}
    tool_data: dict[str, Any] = {"is_demo": False, "source_label": "Q-WATER AP Guard"}
    guided_prefill: dict[str, Any] | None = None

    hard_guard_intents = {
        "emergency_safety",
        "refuse_adversarial",
        "refuse_write_or_control",
        "refuse_other_scope",
        "refuse_invent_number",
        "language_switched",
    }

    active_groq = groq_client if groq_client is not None else get_groq_client()
    groq_model_used: str | None = None
    nlu_intent = nlu.intent

    try:
        if nlu.intent in hard_guard_intents:
            pass
        else:
            planned_calls: list[tuple[str, dict[str, Any]]] = []
            if active_groq is not None:
                role_schemas = get_role_tool_schemas(principal.role)
                groq_tools = await active_groq.select_tools(
                    user_text=text,
                    role_mode=role_mode,
                    locale=eff_loc,
                    tool_schemas=role_schemas,
                    history=list(hist),
                )
                if groq_tools:
                    allowed_names = {s["function"]["name"] for s in role_schemas}
                    planned_calls = [(tn, ta) for tn, ta in groq_tools if tn in allowed_names]
                    if planned_calls and nlu.intent == "unknown_fallback":
                        nlu_intent = _TOOL_TO_INTENT.get(planned_calls[0][0], planned_calls[0][0])

            if not planned_calls:
                mapped_tool = _INTENT_TO_TOOL.get(nlu.intent)
                if mapped_tool:
                    planned_calls = [(mapped_tool, {})]

            for t_name, t_args in planned_calls:
                t_res, t_prefill = await _execute_named_tool(
                    db,
                    principal=principal,
                    tool_name=t_name,
                    args=t_args,
                    eff_loc=eff_loc,
                )
                tools_called.append(t_name)
                tool_results[t_name] = t_res
                tool_data = t_res
                if t_prefill is not None:
                    guided_prefill = t_prefill
    except PermissionError:
        tool_data = {"is_demo": False, "source_label": "RBAC Scope Guard"}
        nlu_intent = "refuse_other_scope"
    except Exception:
        logger.exception("Assistant tool execution failed for intent=%s role=%s", nlu.intent, principal.role.value)
        tool_data = {"is_demo": False, "source_label": "Tool Guard"}
        nlu_intent = "unknown_fallback"

    all_tools_pool: dict[str, Any] = tool_results if tool_results else tool_data
    allowed_nums = collect_allowed_numbers(all_tools_pool)
    grounding_ok = True
    reply_text = ""
    was_fallback = False
    was_refusal = False
    is_est = False

    if nlu_intent not in hard_guard_intents and active_groq is not None and (tool_results or nlu_intent in {"greeting_capabilities", "unknown_fallback"}):
        groq_text = await active_groq.compose_grounded_reply(
            user_text=text,
            role_mode=role_mode,
            locale=eff_loc,
            tool_results=tool_results or {"context": {"note": "Greeting or general capability question; answer without inventing statistics."}},
            history=list(hist),
        )
        if groq_text:
            ok_g, _blocked = verify_numeric_grounding(
                groq_text,
                allowed_numbers=allowed_nums,
                static_whitelist=_STATIC_SAFE_CONSTANTS,
            )
            if ok_g:
                reply_text = groq_text
                groq_model_used = active_groq.active_model
                was_fallback = False
                is_est = bool(any(v.get("is_demo") for v in tool_results.values()) if tool_results else False)

    if not reply_text:
        reply_text, was_fallback, was_refusal, is_est = _compose_localized_reply(
            intent=nlu_intent,
            loc=eff_loc,
            role=role_mode,
            data=tool_data,
        )
        grounding_ok, _blocked = verify_numeric_grounding(
            reply_text,
            allowed_numbers=allowed_nums,
            static_whitelist=_STATIC_SAFE_CONSTANTS,
        )
        if not grounding_ok:
            reply_text = (
                "I could not verify exact numbers for this answer from official records. "
                "Please check the dashboard card directly or call Helpdesk 1800-425-0000."
            )
            was_fallback = True

    hist.append({"user": text[:200], "assistant": reply_text[:200]})
    tts_res = await get_tts_provider().synthesize(
        text=reply_text,
        locale=eff_loc,
        low_bandwidth=low_bandwidth,
        speed=speech_speed,
    )
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    if tool_results:
        citations = [str(v.get("source_label")) for v in tool_results.values() if v.get("source_label")]
        source_citation = " + ".join(dict.fromkeys(citations)) or "Q-WATER AP Verified Ledger"
        any_demo = any(bool(v.get("is_demo", False)) for v in tool_results.values())
    else:
        source_citation = str(tool_data.get("source_label") or "Q-WATER AP Verified Ledger")
        any_demo = bool(tool_data.get("is_demo", False))

    status_badge = f"groq:{groq_model_used}" if groq_model_used else "demo_validated_only"

    # Log anonymized analytics (zero farmer PII)
    db.add(
        AssistantAnalyticsEvent(
            role_mode=role_mode,
            locale=eff_loc,
            detected_locale=nlu.detected_locale,
            intent=nlu_intent,
            tool_used=tools_called[0] if tools_called else "none",
            topic_label=nlu_intent.replace("_", " "),
            grounding_passed=grounding_ok,
            was_fallback=was_fallback,
            was_refusal=was_refusal,
            latency_ms=latency_ms,
            input_mode=input_mode,
        )
    )
    await db.flush()

    return AssistantReply(
        reply_text=reply_text,
        detected_locale=nlu.detected_locale,
        effective_locale=eff_loc,
        intent=nlu_intent,
        tools_called=tools_called,
        source_citation=source_citation,
        is_demo=any_demo,
        is_estimated=is_est,
        grounding_passed=grounding_ok,
        was_fallback=was_fallback,
        was_refusal=was_refusal,
        latency_ms=latency_ms,
        tts=tts_res,
        guided_prefill=guided_prefill,
        status_badge=status_badge,
    )
