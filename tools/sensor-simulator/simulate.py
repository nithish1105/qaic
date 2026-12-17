#!/usr/bin/env python3
"""Q-WATER AP standalone IoT device & gateway simulator (HTTP + MQTT, no hardware needed).

Usage examples:
  python tools/sensor-simulator/simulate.py --protocol http --mode once
  python tools/sensor-simulator/simulate.py --protocol http --fault flatline --device SIM-PZ-KRS-01
  python tools/sensor-simulator/simulate.py --protocol http --mode load-test --count 1500
  python tools/sensor-simulator/simulate.py --protocol mqtt --mqtt-host 127.0.0.1 --mode once
"""

from __future__ import annotations

import argparse
import json
import math
import socket
import ssl
import struct
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from random import Random
from typing import Any


def _mqtt_rem_len(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n % 128
        n //= 128
        if n > 0:
            b |= 128
        out.append(b)
        if n == 0:
            return bytes(out)


def _mqtt_str(s: str) -> bytes:
    raw = s.encode("utf-8")
    return struct.pack("!H", len(raw)) + raw


def mqtt_publish_packet(topic: str, payload: bytes) -> bytes:
    body = _mqtt_str(topic) + payload
    return b"\x30" + _mqtt_rem_len(len(body)) + body


def mqtt_connect_packet(client_id: str) -> bytes:
    body = _mqtt_str("MQTT") + b"\x04\x02" + struct.pack("!H", 60) + _mqtt_str(client_id)
    return b"\x10" + _mqtt_rem_len(len(body)) + body


def build_sample_frames(
    *,
    rng: Random,
    step: int,
    fault: str = "none",
    target_device: str = "SIM-PZ-KRS-01",
    district_lgd: int = 510,
) -> list[dict[str, Any]]:
    """Build realistic readings across piezometer, canal flow, soil moisture, rain & surface water."""
    now = datetime.now(timezone.utc)
    obs_ts = now - timedelta(hours=36) if fault == "backfill" else now

    pz_val = round(7.45 + 0.08 * math.sin(step * 0.4) + rng.uniform(-0.03, 0.03), 3)
    if fault == "spike":
        pz_val = 29.8  # sudden unphysical spike vs ~7.5m baseline
    elif fault == "flatline":
        pz_val = 7.45000
    elif fault == "drift":
        pz_val = round(7.45 + 0.85 * max(1, step), 3)

    frames: list[dict[str, Any]] = [
        {
            "schema_version": "1.0",
            "firmware_version": "2.4.1",
            "device_code": target_device,
            "device_type": "piezometer_dwlr",
            "observed_at": obs_ts.isoformat(),
            "sequence_no": 1000 + step,
            "idempotency_key": f"{target_device}:{obs_ts.isoformat()}:step{step}",
            "is_backfill": fault == "backfill",
            "is_demo": True,
            "topic": f"qwater/ap/{district_lgd}/devices/{target_device}/telemetry",
            "measurements": [{"metric_type": "depth_to_water_m", "value": pz_val, "unit": "m"}],
            "health": {"battery_pct": 87.2, "signal_dbm": -78.0},
        },
        {
            "schema_version": "1.0",
            "firmware_version": "3.0.2",
            "device_code": "SIM-CFM-KRS-HEAD",
            "device_type": "canal_flow_meter",
            "observed_at": obs_ts.isoformat(),
            "sequence_no": 2000 + step,
            "idempotency_key": f"SIM-CFM-KRS-HEAD:{obs_ts.isoformat()}:step{step}",
            "is_demo": True,
            "topic": f"qwater/ap/{district_lgd}/devices/SIM-CFM-KRS-HEAD/telemetry",
            "measurements": [
                {"metric_type": "canal_flow_cusecs", "value": round(410.0 + rng.uniform(-12.0, 12.0), 2), "unit": "cusecs"}
            ],
            "health": {"battery_pct": 94.0, "signal_dbm": -71.0},
        },
        {
            "schema_version": "1.0",
            "firmware_version": "1.8.0",
            "device_code": "SIM-SMS-KRS-01",
            "device_type": "soil_moisture_sensor",
            "observed_at": obs_ts.isoformat(),
            "sequence_no": 3000 + step,
            "idempotency_key": f"SIM-SMS-KRS-01:{obs_ts.isoformat()}:step{step}",
            "is_demo": True,
            "topic": f"qwater/ap/{district_lgd}/devices/SIM-SMS-KRS-01/telemetry",
            "measurements": [
                {"metric_type": "soil_moisture_pct", "value": round(32.5 + rng.uniform(-1.5, 1.5), 2), "unit": "%"}
            ],
            "health": {"battery_pct": 76.5, "signal_dbm": -84.0},
        },
        {
            "schema_version": "1.0",
            "firmware_version": "1.5.1",
            "device_code": "SIM-RG-KRS-01",
            "device_type": "rain_gauge",
            "observed_at": obs_ts.isoformat(),
            "sequence_no": 4000 + step,
            "idempotency_key": f"SIM-RG-KRS-01:{obs_ts.isoformat()}:step{step}",
            "is_demo": True,
            "topic": f"qwater/ap/{district_lgd}/devices/SIM-RG-KRS-01/telemetry",
            "measurements": [{"metric_type": "rainfall_mm", "value": round(max(0.0, rng.uniform(-1.0, 6.0)), 1), "unit": "mm"}],
            "health": {"battery_pct": 92.0, "signal_dbm": -75.0},
        },
        {
            "schema_version": "1.0",
            "firmware_version": "2.2.0",
            "device_code": "SIM-SWL-PRK-01",
            "device_type": "surface_water_level_sensor",
            "observed_at": obs_ts.isoformat(),
            "sequence_no": 5000 + step,
            "idempotency_key": f"SIM-SWL-PRK-01:{obs_ts.isoformat()}:step{step}",
            "is_demo": True,
            "topic": f"qwater/ap/{district_lgd}/devices/SIM-SWL-PRK-01/telemetry",
            "measurements": [{"metric_type": "surface_water_level_m", "value": round(16.55 + rng.uniform(-0.04, 0.04), 2), "unit": "m"}],
            "health": {"battery_pct": 98.0, "signal_dbm": -65.0},
        },
    ]

    if fault == "malformed":
        frames.append({"device_code": target_device, "schema_version": "9.9", "measurements": []})

    return frames


def post_http_batch(url: str, *, gateway_code: str, token: str, frames: list[dict[str, Any]]) -> dict[str, Any]:
    body = json.dumps(
        {
            "schema_version": "1.0",
            "gateway_code": gateway_code,
            "device_token": token,
            "is_demo": True,
            "frames": frames,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Device-Token": token,
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))  # type: ignore[no-any-return]


def publish_mqtt_batch(
    host: str,
    port: int,
    *,
    gateway_code: str,
    token: str,
    district_lgd: int,
    frames: list[dict[str, Any]],
    use_tls: bool = False,
) -> None:
    sock = socket.create_connection((host, port), timeout=10)
    if use_tls:
        sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
    with sock:
        sock.sendall(mqtt_connect_packet(gateway_code))
        time.sleep(0.05)
        topic = f"qwater/ap/{district_lgd}/gateways/{gateway_code}/batch"
        payload = json.dumps({"gateway_code": gateway_code, "device_token": token, "frames": frames}).encode("utf-8")
        sock.sendall(mqtt_publish_packet(topic, payload))


def main() -> None:
    parser = argparse.ArgumentParser(description="Q-WATER AP Sensor Simulator")
    parser.add_argument("--protocol", choices=["http", "mqtt"], default="http")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000/api/v1/iot/ingest")
    parser.add_argument("--mqtt-host", default="127.0.0.1")
    parser.add_argument("--mqtt-port", type=int, default=1883)
    parser.add_argument("--gateway-code", default="SIM-GW-KRS-01")
    parser.add_argument("--device", default="SIM-PZ-KRS-01")
    parser.add_argument("--token", default="qwdev_demo_simulator_local_token_2026")
    parser.add_argument("--district-lgd", type=int, default=510)
    parser.add_argument("--fault", choices=["none", "spike", "flatline", "drift", "backfill", "malformed"], default="none")
    parser.add_argument("--mode", choices=["once", "stream", "load-test"], default="once")
    parser.add_argument("--count", type=int, default=1200)
    parser.add_argument("--interval-sec", type=float, default=2.0)
    args = parser.parse_args()

    rng = Random(42)
    if args.mode == "load-test":
        base_ts = datetime.now(timezone.utc) - timedelta(hours=24)
        frames = [
            {
                "schema_version": "1.0",
                "firmware_version": "2.4.1",
                "device_code": args.device,
                "observed_at": (base_ts + timedelta(seconds=i * 5)).isoformat(),
                "sequence_no": 10000 + i,
                "idempotency_key": f"load-{int(base_ts.timestamp())}-{i}",
                "is_demo": True,
                "measurements": [{"metric_type": "depth_to_water_m", "value": round(7.4 + 0.05 * math.sin(i * 0.1), 4), "unit": "m"}],
            }
            for i in range(args.count)
        ]
        t0 = time.perf_counter()
        resp = post_http_batch(args.api_url, gateway_code=args.gateway_code, token=args.token, frames=frames)
        elapsed = max(1e-4, time.perf_counter() - t0)
        rps = args.count / elapsed
        print(json.dumps({"sent": args.count, "elapsed_sec": round(elapsed, 3), "readings_per_sec": round(rps, 1), "response": resp}, indent=2))
        return

    iterations = 1 if args.mode == "once" else 10
    for step in range(iterations):
        frames = build_sample_frames(
            rng=rng,
            step=step,
            fault=args.fault,
            target_device=args.device,
            district_lgd=args.district_lgd,
        )
        if args.protocol == "http":
            try:
                out = post_http_batch(args.api_url, gateway_code=args.gateway_code, token=args.token, frames=frames)
                print(f"[step={step}] HTTP ingest result:", json.dumps(out))
            except urllib.error.HTTPError as exc:
                print(f"[step={step}] HTTP {exc.code}: {exc.read().decode()}")
        else:
            publish_mqtt_batch(
                args.mqtt_host,
                args.mqtt_port,
                gateway_code=args.gateway_code,
                token=args.token,
                district_lgd=args.district_lgd,
                frames=frames,
            )
            print(f"[step={step}] Published {len(frames)} frames to MQTT {args.mqtt_host}:{args.mqtt_port}")
        if step + 1 < iterations:
            time.sleep(args.interval_sec)


if __name__ == "__main__":
    main()
