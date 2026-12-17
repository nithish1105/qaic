"""Multilingual grounded voice & chat assistant for Q-WATER AP farmers and officials."""

from app.assistant.engine import process_assistant_query
from app.assistant.grounding import sanitize_untrusted_text, verify_numeric_grounding
from app.assistant.nlu import classify_intent_and_language, detect_language

__all__ = [
    "classify_intent_and_language",
    "process_assistant_query",
    "sanitize_untrusted_text",
    "verify_numeric_grounding",
    "detect_language",
]
