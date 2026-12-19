"""Application settings loaded from environment variables (never hardcoded secrets)."""

from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVER_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = SERVER_ROOT.parent


class Settings(BaseSettings):
    """Typed environment settings."""

    model_config = SettingsConfigDict(
        env_file=(".env", str(REPO_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Q-WATER AP API"
    app_version: str = "0.4.0"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    log_level: str = "INFO"
    sentry_dsn: str | None = Field(default=None, description="Optional Sentry DSN (disabled by default).")

    # Security keys (must be supplied via environment in staging/production)
    secret_key: str = Field(
        default="",
        description="HMAC/JWT signing secret (>=32 chars in non-dev environments).",
    )
    encryption_key: str = Field(
        default="",
        description="Key material used for PII & TOTP secret encryption at rest.",
    )
    mobile_hmac_key: str = Field(
        default="",
        description="Key material used for deterministic blind-index mobile lookup.",
    )

    # Database & Redis
    database_url: str = Field(
        default=f"sqlite+aiosqlite:///{(SERVER_ROOT / 'qwater_dev.db').as_posix()}",
        description="Async SQLAlchemy database URL (PostgreSQL+PostGIS in Docker/prod).",
    )
    redis_url: str | None = Field(
        default=None,
        description="Redis connection URL. In development/test, falls back to fakeredis if unset.",
    )
    allow_fake_redis: bool = True

    # Auth, cookies, CSRF, lockout
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 14
    otp_ttl_seconds: int = 300
    otp_max_verify_attempts: int = 5
    lockout_threshold: int = 5
    lockout_base_seconds: int = 60
    lockout_max_seconds: int = 1800

    access_cookie_name: str = "qwater_access"
    refresh_cookie_name: str = "qwater_refresh"
    csrf_cookie_name: str = "qwater_csrf"
    cookie_secure: bool | None = None
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_domain: str | None = None

    # CORS
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3005",
            "http://127.0.0.1:3005",
        ]
    )

    # Pluggable integrations
    sms_provider: Literal["console", "webhook"] = "console"
    sms_webhook_url: str | None = None
    whatsapp_provider: Literal["console", "webhook"] = "console"
    whatsapp_webhook_url: str | None = None
    push_provider: Literal["console", "webhook"] = "console"
    push_webhook_url: str | None = None
    email_provider: Literal["console", "webhook"] = "console"
    email_webhook_url: str | None = None
    ocr_provider: Literal["local", "tesseract", "paddleocr", "cloud"] = "local"
    ocr_cloud_url: str | None = None
    ocr_cloud_api_key: str | None = None
    storage_backend: Literal["local", "s3"] = "local"
    upload_dir: str = str(SERVER_ROOT / "uploads")
    max_upload_mb: int = 10
    s3_bucket: str | None = None
    s3_region: str | None = None
    virus_scanner: Literal["noop", "clamav"] = "noop"
    clamav_host: str | None = None
    clamav_port: int = 3310

    # Data & seed paths
    boundary_data_dir: str = str(REPO_ROOT / "frontend" / "public" / "data")
    raw_climate_data_dir: str = str(REPO_ROOT / "data" / "raw")
    ml_artifacts_dir: str = str(SERVER_ROOT / "ml_artifacts")
    # External climate & EO connectors (optional; env vars only, offline/demo fallback by default)
    nasa_power_base_url: str = "https://power.larc.nasa.gov/api/temporal/daily/point"
    cdsapi_url: str | None = None
    cdsapi_key: str | None = None
    sentinel_stac_url: str = "https://earth-search.aws.element84.com/v1"
    sentinel_api_token: str | None = None
    enable_live_external_connectors: bool = False
    # Optimizer & experimental quantum limits (hardware provider disabled by default)
    max_qaoa_qubits: int = 24
    enable_quantum_hardware_provider: bool = False
    quantum_hardware_token: str | None = None
    quantum_hardware_backend: str | None = None
    quantum_hardware_instance: str | None = None
    quantum_hardware_timeout_sec: int = 180
    # Dev-only seed password override (ignored outside development)
    seed_admin_password: str | None = None
    seed_admin_totp_secret: str | None = None
    # Prompt 10 IoT MQTT & Voice Assistant adapter settings
    mqtt_broker_host: str = "127.0.0.1"
    mqtt_broker_port: int = 1883
    mqtt_tls_enabled: bool = False
    assistant_stt_provider: Literal["browser", "local_wav", "whisper_webhook"] = "local_wav"
    assistant_tts_provider: Literal["browser", "local_wav", "indic_webhook"] = "local_wav"
    assistant_llm_provider: Literal["deterministic", "groq", "openai_compatible"] = "groq"
    groq_api_key: str | None = Field(default=None, description="Groq API key loaded from env/.env")
    groq: str | None = Field(default=None, description="Optional lowercase groq env alias")
    groq_model: str = Field(default="qwen/qwen3.8-27b", description="Primary Groq chat model ID")
    groq_fallback_models: list[str] = Field(
        default_factory=lambda: ["openai/gpt-oss-120b", "openai/gpt-oss-20b"],
        description="Fallback Groq chat models if primary returns model_not_found",
    )
    groq_stt_model: str = Field(default="whisper-large-v3-turbo", description="Groq Whisper STT model ID")
    groq_base_url: str = Field(default="https://api.groq.com/openai/v1", description="Groq API base URL")
    assistant_rate_limit_per_min: int = 30
    assistant_voice_rate_limit_per_min: int = 15
    assistant_retain_audio_default: bool = False

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: object) -> object:
        if isinstance(value, str):
            raw = value.strip()
            if raw.startswith("postgres://"):
                return "postgresql+asyncpg://" + raw[len("postgres://") :]
            if raw.startswith("postgresql://"):
                return "postgresql+asyncpg://" + raw[len("postgresql://") :]
            return raw
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: object) -> list[str]:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return ["http://localhost:3000"]

    @model_validator(mode="after")
    def _validate_security_defaults(self) -> Settings:
        if self.app_env in {"staging", "production"}:
            if len(self.secret_key) < 32 or "replace-with" in self.secret_key.lower():
                raise ValueError("SECRET_KEY must be >= 32 characters in staging/production.")
            if len(self.encryption_key) < 32:
                raise ValueError("ENCRYPTION_KEY must be >= 32 characters in staging/production.")
            if not self.redis_url:
                raise ValueError("REDIS_URL is required in staging/production.")
        else:
            # Generate deterministic process-local dev keys when running unconfigured tests/dev
            # rather than embedding weak hardcoded string tokens into versioned settings.
            if not self.secret_key:
                self.secret_key = secrets.token_urlsafe(48)
            if not self.encryption_key:
                self.encryption_key = self.secret_key
            if not self.mobile_hmac_key:
                self.mobile_hmac_key = self.encryption_key
        if not self.mobile_hmac_key:
            self.mobile_hmac_key = self.encryption_key
        if self.cookie_secure is None:
            self.cookie_secure = self.app_env in {"staging", "production"}
        return self

    @property
    def resolved_groq_api_key(self) -> str | None:
        raw = (self.groq_api_key or self.groq or "").strip()
        return raw or None

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached application settings singleton."""
    return Settings()
