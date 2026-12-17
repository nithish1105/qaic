"""Cryptographic primitives: Argon2id passwords, TOTP MFA, Fernet PII, HMAC lookup, JWT, CSRF."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError, InvalidHashError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings

# OWASP recommended Argon2id parameters
_password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
)

_COMMON_WEAK_PASSWORDS = {
    "password",
    "password123",
    "admin123",
    "qwater123",
    "qwerty123",
    "1234567890",
    "letmein",
}


def hash_password(plain_password: str) -> str:
    """Hash a password with Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a password against an Argon2id hash using constant-time verification."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """Return True if stored Argon2id parameters need upgrading."""
    return _password_hasher.check_needs_rehash(password_hash)


def validate_password_policy(password: str) -> list[str]:
    """Return list of password policy violations (empty if compliant)."""
    errors: list[str] = []
    if len(password) < 12:
        errors.append("Password must be at least 12 characters long.")
    if not re.search(r"[A-Z]", password):
        errors.append("Password must contain at least one uppercase letter.")
    if not re.search(r"[a-z]", password):
        errors.append("Password must contain at least one lowercase letter.")
    if not re.search(r"[0-9]", password):
        errors.append("Password must contain at least one digit.")
    if not re.search(r"[^A-Za-z0-9]", password):
        errors.append("Password must contain at least one special character.")
    if password.lower() in _COMMON_WEAK_PASSWORDS:
        errors.append("Password is too common.")
    return errors


def _fernet_from_settings(settings: Settings) -> Fernet:
    """Derive a valid 32-byte URL-safe base64 Fernet key via SHA-256 KDF."""
    digest = hashlib.sha256(settings.encryption_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_pii(plaintext: str, settings: Settings) -> str:
    """Encrypt PII (mobile number, TOTP secret) symmetrically for storage at rest."""
    return _fernet_from_settings(settings).encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_pii(ciphertext: str, settings: Settings) -> str:
    """Decrypt stored PII ciphertext."""
    try:
        return _fernet_from_settings(settings).decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored secret with current encryption key.") from exc


def normalize_indian_mobile(raw_mobile: str) -> str:
    """Normalize mobile number into strict E.164 format (+91XXXXXXXXXX or international +...)."""
    cleaned = re.sub(r"[\s\-()]+", "", raw_mobile.strip())
    if re.fullmatch(r"[6-9]\d{9}", cleaned):
        return f"+91{cleaned}"
    if re.fullmatch(r"91[6-9]\d{9}", cleaned):
        return f"+{cleaned}"
    if re.fullmatch(r"\+91[6-9]\d{9}", cleaned):
        return cleaned
    if re.fullmatch(r"\+\d{8,15}", cleaned):
        return cleaned
    raise ValueError("Invalid mobile number format. Expected 10-digit Indian mobile or E.164.")


def mobile_blind_index(mobile_e164: str, settings: Settings) -> str:
    """Deterministic keyed HMAC-SHA256 hash allowing lookup without storing plaintext mobile."""
    return hmac.new(
        settings.mobile_hmac_key.encode("utf-8"),
        mobile_e164.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def mask_mobile(mobile_e164: str) -> str:
    """Return masked mobile display string (+91******3210)."""
    if len(mobile_e164) <= 6:
        return "*" * len(mobile_e164)
    return f"{mobile_e164[:3]}******{mobile_e164[-4:]}"


def generate_totp_secret() -> str:
    """Generate a base32 TOTP shared secret."""
    return pyotp.random_base32()


def build_totp_uri(secret: str, email: str, issuer: str = "Q-WATER AP") -> str:
    """Return otpauth:// provisioning URI for authenticator apps."""
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=issuer)


def verify_totp_code(secret: str, code: str) -> bool:
    """Verify a 6-digit TOTP code allowing +-30s clock skew."""
    cleaned = re.sub(r"\s+", "", code)
    if not cleaned.isdigit():
        return False
    return pyotp.TOTP(secret).verify(cleaned, valid_window=1)


def create_access_token(
    *,
    user_id: str,
    role: str,
    session_id: str,
    settings: Settings,
) -> tuple[str, datetime]:
    """Sign short-lived JWT access token."""
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.access_token_ttl_minutes)
    payload: dict[str, Any] = {
        "sub": user_id,
        "role": role,
        "sid": session_id,
        "type": "access",
        "jti": secrets.token_urlsafe(12),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.secret_key, algorithm="HS256")
    return token, expires_at


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Decode and validate an access token, raising jwt.PyJWTError on invalid/expired."""
    payload: dict[str, Any] = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    if payload.get("type") != "access" or not payload.get("sub") or not payload.get("sid"):
        raise jwt.InvalidTokenError("Malformed Q-WATER AP access token.")
    return payload


def generate_refresh_token() -> tuple[str, str]:
    """Return (raw_token_for_cookie, sha256_hash_for_db)."""
    raw = secrets.token_urlsafe(48)
    digest = hash_token(raw)
    return raw, digest


def hash_token(raw_token: str) -> str:
    """Hash opaque tokens (refresh tokens, OTPs) with SHA-256."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    """Generate a high-entropy CSRF double-submit token."""
    return secrets.token_urlsafe(32)


def verify_csrf_tokens(cookie_token: str | None, header_token: str | None) -> bool:
    """Constant-time double-submit CSRF validation."""
    if not cookie_token or not header_token:
        return False
    return hmac.compare_digest(cookie_token, header_token)


def generate_otp_code(length: int = 6) -> str:
    """Generate a cryptographically random numeric OTP code."""
    upper = 10**length
    value = secrets.randbelow(upper)
    return f"{value:0{length}d}"
