# Q-WATER AP — IoT Telemetry Payload Specification (v1.0)

> **Principle:** Sensor telemetry is inherently noisy. Every ingested payload retains raw sensor values, unit metadata, timestamp provenance, calibration state, and `is_demo` flags. No unvalidated reading is ever displayed as verified ground truth.

---

## 1. Transport Protocols & MQTT Topic Hierarchy

Q-WATER AP supports two authenticated ingestion transports:
1. **Primary (Field Gateways & RTUs):** MQTT v3.1.1 / v5 over TLS (`mqtts://<host>:8883`), bridged into `/server/app/iot/mqtt_worker.py` (local dev also exposes `1883` inside Docker Compose).
2. **HTTP Fallback:** `POST /api/v1/iot/ingest` for cellular/NB-IoT nodes or legacy RTUs unable to maintain persistent MQTT sessions.

### MQTT Topic Namespace & ACLs

Per-device X.509 CN or device token claims restrict publish permissions strictly to the provisioned `tenant` / `district_lgd` / `device_code` prefix:

| Topic Pattern | Direction | QoS | Purpose |
| --- | --- | --- | --- |
| `qwater/ap/{district_lgd}/devices/{device_code}/telemetry` | Device -> Broker | `1` (At least once) | Individual sensor readings & backfills |
| `qwater/ap/{district_lgd}/devices/{device_code}/health` | Device -> Broker | `1` | Battery voltage, RSSI/SNR, internal errors |
| `qwater/ap/{district_lgd}/gateways/{gateway_code}/batch` | Gateway -> Broker | `1` | Compressed/batched offline-buffered frames |
| `qwater/ap/{district_lgd}/devices/{device_code}/ack` | Platform -> Device | `0` | Ingestion receipt & dead-letter notice |

Subscribing or publishing across districts or sibling `device_code` topics is rejected by broker ACLs (`mosquitto/acl`) and enforced identically in the backend ingestion guard (`server/app/iot/security.py`).

---

## 2. Canonical Envelope Fields

Every single telemetry message and every frame inside a gateway batch MUST carry:

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `schema_version` | string | Yes | Currently `"1.0"` |
| `firmware_version` | string | Yes | Semantic firmware string e.g. `"2.1.4"` |
| `device_code` | string | Yes | Unique provisioned identifier (max 64 chars) |
| `device_type` | string | Yes | One of `piezometer_dwlr`, `canal_flow_meter`, `soil_moisture_sensor`, `rain_gauge`, `surface_water_level_sensor`, `iot_gateway` |
| `observed_at` | ISO-8601 UTC | Yes | Sensor measurement timestamp (`Z` or explicit offset). Never overwritten on backfill. |
| `sequence_no` | integer >= 0 | Yes | Monotonic per-boot/cumulative counter used with `observed_at` for replay/duplicate protection |
| `idempotency_key` | string | Recommended | Deterministic hash e.g. `"{device_code}:{observed_at}:{metric_type}"`; backend generates one if omitted |
| `is_backfill` | boolean | No (default `false`) | `true` when flushing SD/flash ring-buffer after connectivity outage |
| `is_demo` | boolean | No (default `false`) | `true` for simulated / synthetic streams |
| `measurements` | object[] | Yes | Array of `{ "metric_type": str, "value": float, "unit": str }` |
| `health` | object | No | `{ "battery_pct": float, "signal_dbm": float, "temp_c": float }` |

---

## 3. Device-Type JSON Examples

### 3.1 Piezometer + DWLR (`piezometer_dwlr`)
```json
{
  "schema_version": "1.0",
  "firmware_version": "2.4.1",
  "device_code": "SIM-PZ-KRS-01",
  "device_type": "piezometer_dwlr",
  "observed_at": "2026-11-15T06:00:00Z",
  "sequence_no": 4120,
  "idempotency_key": "SIM-PZ-KRS-01:2026-11-15T06:00:00Z:depth_to_water_m",
  "is_backfill": false,
  "is_demo": true,
  "measurements": [
    { "metric_type": "depth_to_water_m", "value": 8.42, "unit": "m" },
    { "metric_type": "water_temp_c", "value": 27.6, "unit": "C" }
  ],
  "health": { "battery_pct": 88.5, "signal_dbm": -79.0 }
}
```

### 3.2 Canal Flow Meter (`canal_flow_meter`)
```json
{
  "schema_version": "1.0",
  "firmware_version": "3.0.2",
  "device_code": "SIM-CFM-KRS-HEAD",
  "device_type": "canal_flow_meter",
  "observed_at": "2026-11-15T06:15:00Z",
  "sequence_no": 891,
  "is_backfill": false,
  "is_demo": true,
  "measurements": [
    { "metric_type": "canal_flow_cusecs", "value": 415.0, "unit": "cusecs" },
    { "metric_type": "water_level_m", "value": 1.94, "unit": "m" },
    { "metric_type": "gate_opening_pct", "value": 45.0, "unit": "%" }
  ],
  "health": { "battery_pct": 94.0, "signal_dbm": -71.0 }
}
```

### 3.3 Multi-Depth Soil Moisture Sensor (`soil_moisture_sensor`)
```json
{
  "schema_version": "1.0",
  "firmware_version": "1.8.0",
  "device_code": "SIM-SMS-KRS-589072",
  "device_type": "soil_moisture_sensor",
  "observed_at": "2026-11-15T06:30:00Z",
  "sequence_no": 1244,
  "is_demo": true,
  "measurements": [
    { "metric_type": "soil_moisture_pct", "value": 31.4, "unit": "%" },
    { "metric_type": "soil_ec_ds_m", "value": 0.48, "unit": "dS/m" }
  ],
  "health": { "battery_pct": 76.2, "signal_dbm": -88.5 }
}
```

### 3.4 Automatic Rain Gauge (`rain_gauge`)
```json
{
  "schema_version": "1.0",
  "firmware_version": "1.5.1",
  "device_code": "SIM-RG-KRS-01",
  "device_type": "rain_gauge",
  "observed_at": "2026-11-15T06:00:00Z",
  "sequence_no": 552,
  "is_demo": true,
  "measurements": [
    { "metric_type": "rainfall_mm", "value": 14.5, "unit": "mm" }
  ],
  "health": { "battery_pct": 91.0, "signal_dbm": -82.0 }
}
```

### 3.5 Surface Water-Level Sensor (`surface_water_level_sensor`)
```json
{
  "schema_version": "1.0",
  "firmware_version": "2.2.0",
  "device_code": "SIM-SWL-PRK-01",
  "device_type": "surface_water_level_sensor",
  "observed_at": "2026-11-15T06:00:00Z",
  "sequence_no": 3102,
  "is_demo": true,
  "measurements": [
    { "metric_type": "surface_water_level_m", "value": 16.82, "unit": "m" }
  ],
  "health": { "battery_pct": 97.4, "signal_dbm": -69.0 }
}
```

### 3.6 IoT Gateway Batched Format (`iot_gateway`)
Gateways aggregate downstream LoRaWAN/RS-485 field nodes and flush offline-buffered frames out of chronological order (`is_backfill: true`):
```json
{
  "schema_version": "1.0",
  "gateway_code": "SIM-GW-KRS-01",
  "sent_at": "2026-11-15T07:05:00Z",
  "is_demo": true,
  "frames": [
    {
      "schema_version": "1.0",
      "firmware_version": "2.4.1",
      "device_code": "SIM-PZ-KRS-01",
      "device_type": "piezometer_dwlr",
      "observed_at": "2026-11-14T18:00:00Z",
      "sequence_no": 4108,
      "is_backfill": true,
      "is_demo": true,
      "measurements": [{ "metric_type": "depth_to_water_m", "value": 8.47, "unit": "m" }]
    },
    {
      "schema_version": "1.0",
      "firmware_version": "1.8.0",
      "device_code": "SIM-SMS-KRS-589072",
      "device_type": "soil_moisture_sensor",
      "observed_at": "2026-11-14T18:30:00Z",
      "sequence_no": 1239,
      "is_backfill": true,
      "is_demo": true,
      "measurements": [{ "metric_type": "soil_moisture_pct", "value": 29.8, "unit": "%" }]
    }
  ]
}
```

---

## 4. Offline Buffering, Late Data & Dead-Letter Handling
- **Idempotency:** Duplicate deliveries sharing the same `idempotency_key` are safely acknowledged without inserting duplicate rows or triggering duplicate alerts.
- **Late & Backfill Tolerance:** Readings up to `90 days` old are ingested as `is_backfill=true` preserving `observed_at`. Future timestamps (`> now + 10 min`) or invalid schemas are quarantined into `sensor_dead_letters` with explicit error codes instead of silently failing or corrupting rollups.
