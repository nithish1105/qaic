"""Pluggable upload storage (outside web root) with type/size checks and virus scan hook."""

from __future__ import annotations

import hashlib
import io
import re
import socket
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

import aiofiles
from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import Settings

ALLOWED_CONTENT_TYPES: dict[str, set[str]] = {
    "application/pdf": {".pdf"},
    "image/png": {".png"},
    "image/jpeg": {".jpg", ".jpeg"},
}


@dataclass(frozen=True)
class StoredFile:
    storage_key: str
    original_filename: str
    content_type: str
    size_bytes: int
    sha256_hex: str
    scan_status: str


class VirusScanner(ABC):
    """Hook interface for scanning uploaded attachments prior to persistence."""

    @abstractmethod
    async def scan_bytes(self, payload: bytes, filename: str) -> str:
        """Return 'clean' or 'quarantined'."""


class NoopVirusScanner(VirusScanner):
    """Default local scanner verifying basic payload sanity (no EICAR test signature)."""

    _EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"

    async def scan_bytes(self, payload: bytes, filename: str) -> str:
        if self._EICAR in payload:
            return "quarantined"
        return "clean"


class ClamAVVirusScanner(VirusScanner):
    """Optional ClamAV clamd TCP INSTREAM scanner."""

    def __init__(self, host: str, port: int = 3310) -> None:
        self.host = host
        self.port = port

    async def scan_bytes(self, payload: bytes, filename: str) -> str:
        try:
            with socket.create_connection((self.host, self.port), timeout=5.0) as sock:
                sock.sendall(b"zINSTREAM\0")
                chunk_size = 8192
                for i in range(0, len(payload), chunk_size):
                    chunk = payload[i : i + chunk_size]
                    sock.sendall(len(chunk).to_bytes(4, "big") + chunk)
                sock.sendall((0).to_bytes(4, "big"))
                reply = sock.recv(1024).decode("utf-8", errors="ignore")
                return "clean" if "OK" in reply and "FOUND" not in reply else "quarantined"
        except OSError:
            return "pending"


class StorageBackend(ABC):
    """Interface for saving/reading uploaded farmer request documents."""

    @abstractmethod
    async def save(self, *, key: str, content: bytes, content_type: str) -> None:
        """Persist bytes safely outside any public web root."""

    @abstractmethod
    async def exists(self, key: str) -> bool:
        """Check whether key is present in storage."""

    @abstractmethod
    async def load(self, *, key: str) -> bytes:
        """Load stored bytes safely by key."""


class LocalDiskStorageBackend(StorageBackend):
    """Stores uploads in a non-web-served local directory using sanitized UUID keys."""

    def __init__(self, base_dir: str) -> None:
        self.base_path = Path(base_dir).resolve()
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, key: str) -> Path:
        candidate = (self.base_path / key).resolve()
        if not str(candidate).startswith(str(self.base_path)):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid storage key.")
        return candidate

    async def save(self, *, key: str, content: bytes, content_type: str) -> None:
        target = self._resolve_safe_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        async with aiofiles.open(target, "wb") as handle:
            await handle.write(content)

    async def exists(self, key: str) -> bool:
        return self._resolve_safe_path(key).is_file()

    async def load(self, *, key: str) -> bytes:
        target = self._resolve_safe_path(key)
        if not target.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored file not found.")
        async with aiofiles.open(target, "rb") as handle:
            return await handle.read()


def get_storage_backend(settings: Settings) -> StorageBackend:
    return (
        S3StorageBackend(settings.s3_bucket, settings.s3_region)
        if settings.storage_backend == "s3" and settings.s3_bucket
        else LocalDiskStorageBackend(settings.upload_dir)
    )


class S3StorageBackend(StorageBackend):
    """S3-compatible object storage stub (wire boto3 client in production)."""

    def __init__(self, bucket: str, region: str | None) -> None:
        self.bucket = bucket
        self.region = region

    async def save(self, *, key: str, content: bytes, content_type: str) -> None:
        raise NotImplementedError("Install boto3 and configure S3 credentials to enable S3StorageBackend.")

    async def exists(self, key: str) -> bool:
        return False

    async def load(self, *, key: str) -> bytes:
        raise NotImplementedError("S3StorageBackend load not configured.")


def sanitize_filename(raw_name: str | None) -> str:
    base = Path(raw_name or "document.bin").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return cleaned[:120] or "attachment"


def _matches_magic_bytes(content_type: str, payload: bytes) -> bool:
    if content_type == "application/pdf":
        return payload.startswith(b"%PDF-")
    if content_type == "image/png":
        return payload.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/jpeg":
        return payload.startswith(b"\xff\xd8\xff")
    return False


_DANGEROUS_PDF_TOKEN_RE = re.compile(
    rb"/(JavaScript|JS|OpenAction|Launch|RichMedia|EmbeddedFile)\b",
    flags=re.IGNORECASE,
)


def _sanitize_upload_payload(content_type: str, payload: bytes) -> bytes:
    """Re-encode raster images (stripping EXIF/polyglot tails) and block active scripts in PDFs."""
    if content_type in {"image/png", "image/jpeg"}:
        try:
            with Image.open(io.BytesIO(payload)) as img:
                img.verify()
            with Image.open(io.BytesIO(payload)) as clean_raw:
                transposed = ImageOps.exif_transpose(clean_raw)
                out = io.BytesIO()
                if content_type == "image/png":
                    if transposed.mode not in {"RGB", "RGBA", "L", "LA"}:
                        transposed = transposed.convert("RGBA")
                    transposed.save(out, format="PNG", optimize=True)
                else:
                    if transposed.mode != "RGB":
                        transposed = transposed.convert("RGB")
                    transposed.save(out, format="JPEG", quality=92, optimize=True)
                return out.getvalue()
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Image file is corrupt or unreadable after decoding check.",
            ) from exc

    if content_type == "application/pdf":
        if _DANGEROUS_PDF_TOKEN_RE.search(payload):
            raise HTTPException(
                status_code=422,
                detail="PDF contains active/embedded script objects disallowed by upload policy.",
            )
    return payload


async def validate_and_store_upload(
    file: UploadFile,
    *,
    settings: Settings,
    request_id: str,
    prefix: str = "requests",
) -> tuple[StoredFile, bytes]:
    """Validate content-type, extension, magic bytes, size cap, virus scan hook, store safely, and return (meta, bytes)."""
    content_type = (file.content_type or "").lower()
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported file type. Allowed: PDF, PNG, JPEG.",
        )

    safe_name = sanitize_filename(file.filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_CONTENT_TYPES[content_type]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File extension does not match declared Content-Type.",
        )

    payload = await file.read()
    if len(payload) == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
    if len(payload) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds {settings.max_upload_mb} MB limit.",
        )
    if not _matches_magic_bytes(content_type, payload):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File signature does not match declared format.",
        )

    payload = _sanitize_upload_payload(content_type, payload)

    scanner: VirusScanner = (
        ClamAVVirusScanner(settings.clamav_host, settings.clamav_port)
        if settings.virus_scanner == "clamav" and settings.clamav_host
        else NoopVirusScanner()
    )
    scan_status = await scanner.scan_bytes(payload, safe_name)
    if scan_status == "quarantined":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="File rejected by security virus scanner.",
        )

    sha256_hex = hashlib.sha256(payload).hexdigest()
    storage_key = f"{prefix}/{request_id}/{uuid.uuid4().hex}{ext}"

    backend = get_storage_backend(settings)
    await backend.save(key=storage_key, content=payload, content_type=content_type)

    return (
        StoredFile(
            storage_key=storage_key,
            original_filename=safe_name,
            content_type=content_type,
            size_bytes=len(payload),
            sha256_hex=sha256_hex,
            scan_status=scan_status,
        ),
        payload,
    )
