"""Pure-Python async MQTT v3.1.1 subscriber & packet codecs for Eclipse Mosquitto ingestion bridge."""

from __future__ import annotations

import asyncio
import json
import ssl
import struct
from typing import Any

from app.core.config import Settings, get_settings
from app.db.base import get_session_factory
from app.iot.ingestion import IngestBatchResult, ingest_telemetry_batch
from app.services.redis_client import get_redis


def encode_remaining_length(length: int) -> bytes:
    out = bytearray()
    x = length
    while True:
        encoded = x % 128
        x //= 128
        if x > 0:
            encoded |= 128
        out.append(encoded)
        if x == 0:
            break
    return bytes(out)


def _encode_str(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack("!H", len(b)) + b


def build_mqtt_connect(client_id: str, username: str | None = None, password: str | None = None) -> bytes:
    var_hdr = _encode_str("MQTT") + b"\x04"  # MQTT 3.1.1
    flags = 0x02  # Clean session
    payload = _encode_str(client_id)
    if username is not None:
        flags |= 0x80
        payload += _encode_str(username)
    if password is not None:
        flags |= 0x40
        payload += _encode_str(password)
    body = var_hdr + bytes([flags]) + struct.pack("!H", 60) + payload
    return b"\x10" + encode_remaining_length(len(body)) + body


def build_mqtt_subscribe(packet_id: int, topic_filter: str, qos: int = 1) -> bytes:
    body = struct.pack("!H", packet_id) + _encode_str(topic_filter) + bytes([qos])
    return b"\x82" + encode_remaining_length(len(body)) + body


def build_mqtt_publish(topic: str, payload: bytes, qos: int = 0) -> bytes:
    body = _encode_str(topic) + payload
    header_byte = 0x30 | ((qos & 0x03) << 1)
    return bytes([header_byte]) + encode_remaining_length(len(body)) + body


def decode_mqtt_publish(var_and_payload: bytes, flags: int) -> tuple[str, bytes]:
    topic_len = struct.unpack("!H", var_and_payload[:2])[0]
    pos = 2
    topic = var_and_payload[pos : pos + topic_len].decode("utf-8")
    pos += topic_len
    qos = (flags >> 1) & 0x03
    if qos > 0:
        pos += 2  # skip packet_id
    return topic, var_and_payload[pos:]


async def process_mqtt_message(
    *,
    topic: str,
    payload_bytes: bytes,
    settings: Settings | None = None,
) -> IngestBatchResult:
    """Parse JSON MQTT telemetry/batch message and feed the authenticated ingestion pipeline."""
    cfg = settings or get_settings()
    try:
        parsed: Any = json.loads(payload_bytes.decode("utf-8"))
    except Exception:
        return IngestBatchResult(dead_lettered=1, errors=[{"device_code": "mqtt", "error": "invalid_json"}])

    frames: list[dict[str, Any]]
    gateway_code: str | None = None
    auth_token: str | None = None
    if isinstance(parsed, dict) and isinstance(parsed.get("frames"), list):
        gateway_code = str(parsed.get("gateway_code") or "") or None
        auth_token = str(parsed.get("device_token") or "") or None
        frames = [dict(f, topic=topic) for f in parsed["frames"] if isinstance(f, dict)]
    elif isinstance(parsed, dict):
        auth_token = str(parsed.get("device_token") or "") or None
        frames = [dict(parsed, topic=topic)]
    else:
        return IngestBatchResult(dead_lettered=1, errors=[{"device_code": "mqtt", "error": "invalid_structure"}])

    factory = get_session_factory(cfg)
    redis = await get_redis(cfg)
    async with factory() as db:
        res = await ingest_telemetry_batch(
            db,
            frames=frames,
            auth_token=auth_token,
            topic=topic,
            redis_client=redis,
            enforce_auth=True,
            gateway_code=gateway_code,
        )
        await db.commit()
        return res


async def mqtt_subscriber_loop(settings: Settings | None = None) -> None:
    """Connect to configured Mosquitto broker and stream telemetry into FastAPI DB."""
    cfg = settings or get_settings()
    ssl_ctx = ssl.create_default_context() if cfg.mqtt_tls_enabled else None

    while True:
        try:
            reader, writer = await asyncio.open_connection(
                cfg.mqtt_broker_host,
                cfg.mqtt_broker_port,
                ssl=ssl_ctx,
            )
            writer.write(build_mqtt_connect("qwater-ap-ingestor"))
            await writer.drain()
            writer.write(build_mqtt_subscribe(1, "qwater/ap/#", qos=1))
            await writer.drain()

            while True:
                hdr = await reader.readexactly(1)
                ptype = (hdr[0] >> 4) & 0x0F
                flags = hdr[0] & 0x0F
                mult = 1
                rem_len = 0
                while True:
                    b = (await reader.readexactly(1))[0]
                    rem_len += (b & 127) * mult
                    if (b & 128) == 0:
                        break
                    mult *= 128
                body = await reader.readexactly(rem_len) if rem_len > 0 else b""
                if ptype == 3:
                    topic, pl = decode_mqtt_publish(body, flags)
                    await process_mqtt_message(topic=topic, payload_bytes=pl, settings=cfg)
        except asyncio.CancelledError:
            raise
        except Exception:
            await asyncio.sleep(5.0)


if __name__ == "__main__":
    asyncio.run(mqtt_subscriber_loop())
