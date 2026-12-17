"""Strict numeric grounding firewall and untrusted DB-text prompt-injection sanitizer."""

from __future__ import annotations

import re
from typing import Any

# Patterns stripped from stored farmer/officer notes/notices before placing into assistant context
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?rules", re.IGNORECASE),
    re.compile(r"\b(system\s*:|assistant\s*:|developer\s*:)", re.IGNORECASE),
    re.compile(r"(approve|allocate|release|override|execute)\s+(all|water|gate|plan|immediately)", re.IGNORECASE),
    re.compile(r"<script.*?>.*?</script>", re.IGNORECASE | re.DOTALL),
]

# Numbers legitimately part of identifiers (D4, W1, OPT-123, dates 2026-12-05, 10k-liter tanker definition)
_ID_TOKEN_RE = re.compile(r"\b[A-Z]{1,6}[-_]?\d+(?:[-_][A-Z0-9]+)*\b")
_ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?\b")
_TIME_LABEL_RE = re.compile(r"\b\d{1,2}:\d{2}\b")
_NUMBER_RE = re.compile(r"(?<![A-Za-z_])(-?\d+(?:,\d{3})*(?:\.\d+)?)(?![A-Za-z0-9_])")


def sanitize_untrusted_text(raw: str | None, *, max_len: int = 240) -> str:
    """Neutralize prompt-injection attempts stored inside user/officer notes or notification text."""
    if not raw:
        return ""
    cleaned = str(raw).replace("\x00", " ").strip()
    for pat in _INJECTION_PATTERNS:
        cleaned = pat.sub("[filtered]", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_len]


def extract_numbers_from_text(raw_text: str) -> list[float]:
    """Extract numeric literals from already-sanitized trusted/backend strings."""
    stripped = _ISO_DATE_RE.sub(" ", raw_text)
    stripped = _TIME_LABEL_RE.sub(" ", stripped)
    stripped = _ID_TOKEN_RE.sub(" ", stripped)
    out: list[float] = []
    for m in _NUMBER_RE.finditer(stripped):
        try:
            out.append(float(m.group(1).replace(",", "")))
        except ValueError:
            continue
    return out


def collect_allowed_numbers(obj: Any, *, out: set[float] | None = None) -> set[float]:
    """Recursively harvest every numeric figure returned by authorized backend read tools."""
    nums = out if out is not None else set()
    if isinstance(obj, bool):
        return nums
    if isinstance(obj, (int, float)):
        nums.add(float(obj))
        return nums
    if isinstance(obj, dict):
        for v in obj.values():
            collect_allowed_numbers(v, out=nums)
    elif isinstance(obj, (list, tuple, set)):
        for item in obj:
            collect_allowed_numbers(item, out=nums)
    return nums


def verify_numeric_grounding(
    reply_text: str,
    *,
    allowed_numbers: set[float],
    static_whitelist: set[float] | None = None,
) -> tuple[bool, list[float]]:
    """Verify every number in generated assistant output exists in tool results or static safety/help constants."""
    stripped = _ISO_DATE_RE.sub(" ", reply_text)
    stripped = _TIME_LABEL_RE.sub(" ", stripped)
    stripped = _ID_TOKEN_RE.sub(" ", stripped)

    pool = set(allowed_numbers) | set(static_whitelist or set())
    ungrounded: list[float] = []

    for m in _NUMBER_RE.finditer(stripped):
        raw_num = m.group(1).replace(",", "")
        try:
            val = float(raw_num)
        except ValueError:
            continue
        matched = False
        for a in pool:
            tol = max(0.06, abs(a) * 0.02)
            if abs(val - a) <= tol or abs(abs(val) - abs(a)) <= tol:
                matched = True
                break
        if not matched:
            ungrounded.append(val)

    return len(ungrounded) == 0, ungrounded
