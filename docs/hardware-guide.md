# Q-WATER AP — Hardware Engineering, Sensor Classes & Installation Guide

> **Procurement Neutrality Policy:** Q-WATER AP works with any standards-compliant sensor/RTU outputting JSON per `/docs/iot-payload-spec.md`. No commercial brand or proprietary cloud vendor is required or endorsed.

---

## 1. Recommended Sensor Classes & Minimum Specifications

| Sensor Class | Physical Variable & Range | Accuracy / Resolution | Telemetry Interface | Typical Field Notes |
| --- | --- | --- | --- | --- |
| **Piezometer + DWLR** (`piezometer_dwlr`) | Depth to water `0–100 m`, water temp `0–50 °C` | `±0.1% FS` ($\le \pm 2\text{ cm}$), `1 mm` resolution | RS-485 Modbus / SDI-12 -> LoRa/NB-IoT | Use vented cable (barometric compensation) or pair unvented sensor with barologger |
| **Canal Flow Meter** (`canal_flow_meter`) | Open-channel stage + velocity (`0–500 m³/s` equiv.) | Stage `±3 mm`, flow `±2%–5%` | Modbus RTU / pulse / ultrasonic radar bridge | Install in straight lined reach $\ge 10\times$ channel width downstream of gates/bends |
| **Soil Moisture Probe** (`soil_moisture_sensor`) | Volumetric water content `0–60%`, bulk EC `0–10 dS/m` | `±2% VWC` after mineral/black-cotton calibration | SDI-12 / RS-485 | Calibrate separately for AP coastal alluvial vs black cotton (Vertisol) soils |
| **Automatic Rain Gauge** (`rain_gauge`) | Precipitation intensity & accumulation (`0–300 mm/hr`) | `0.2 mm` or `0.5 mm` per tip, `±2%` | Potential-free reed switch pulse | Clear horizon ($45^\circ$ obstruction-free cone); annual siphon/funnel cleaning |
| **Surface Water-Level Sensor** (`surface_water_level_sensor`) | Reservoir / barrage level (`0–60 m` span) | `±2 mm` non-contact radar / `±5 mm` ultrasonic | 4–20 mA / Modbus RTU | Non-contact 80 GHz radar preferred over silt-heavy weirs and flood crests |
| **IoT Gateway / Solar RTU** (`iot_gateway`) | Aggregates `4–32` field sensors, offline SD ring buffer | NTP/GPS clock sync (`< 2 s` drift) | MQTT over TLS (`8883`) + HTTPS fallback | Minimum `30 days` ring-buffer flash for monsoon cellular outages |

---

## 2. Datum Referencing & Field Survey Requirements
1. **Top of Casing / Measuring Point (`measuring_point_height_m` & `elevation_masl`):**
   - Survey the exact physical reference notch (`MP`) on the observation well casing or stilling well against a Survey of India / Irrigation Department GTS benchmark (**m AMSL**).
   - Never modify `elevation_masl` in telemetry firmware—record it centrally in `device_installations` so hydraulic head ($H = Z_{\text{MP}} - D_{\text{WT}}$) stays auditable when a casing cap is replaced.
2. **Sensor Submergence Depth (`sensor_depth_m`):**
   - Record exact cable suspension length from `MP` so dry-well cutoff (`depth_to_water >= sensor_depth_m`) is distinguished from sensor faults.

---

## 3. Enclosure, Power & Protection Standards
- **Ingress Protection:** Submersible probes **IP68**; topside logger & gateway boxes **IP66/IP67** UV-stabilized polycarbonate or stainless steel with breather vent.
- **Power Sizing:** Solar panel `20–40 W` monocrystalline + `12 V / 24 Ah` **LiFePO4** battery (sized for `>= 7` overcast monsoon days autonomy).
- **Lightning & Tamper Protection:** Gas-discharge-tube (GDT) surge arrestors on aerials and RS-485 runs, galvanized earth rod (`< 5 Ω`), tamper reed-switch on enclosure door, and anti-theft steel lock-collar around piezometer standpipe.

---

## 4. Preventive Maintenance Schedule

| Interval | Activity | Target Device Classes | Logged Action |
| --- | --- | --- | --- |
| **Monthly** | Remote battery, RSSI & drift audit via Q-WATER AP | All | Automated alert rules |
| **Quarterly** | Funnel cleaning, stilling-well desilting, check transducer cable zero | Rain gauges, flow meters, surface sensors | `inspect` in `device_maintenance_logs` |
| **Bi-Annual (Pre/Post Monsoon)** | Manual dipper tape check vs DWLR (`±2 cm` tolerance), update `offset`/`slope` | Piezometers + DWLRs, Canal meters | `calibration` in `device_calibrations` |
| **Annual** | Battery load test, solar glass clean, desiccant silica swap (vented cables) | Gateways, vented DWLRs | `maintenance_end` + firmware verify |
