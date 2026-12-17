"""Small, explicitly illustrative dataset; none of these figures are official."""

DATASET_NOTICE = "DEMONSTRATION DATA — illustrative values and routes, not operational guidance"

SOURCES = [
    {"id": "krishna-demo", "name": "Demo Krishna reservoir", "basin": "Krishna", "storage_mcm": 48.0,
     "minimum_reserve_mcm": 12.0, "environmental_release_mcm": 4.0, "drinking_reserve_mcm": 3.0,
     "release_limit_mcm": 16.0, "status": "demonstration"},
    {"id": "godavari-demo", "name": "Demo Godavari reservoir", "basin": "Godavari", "storage_mcm": 70.0,
     "minimum_reserve_mcm": 32.0, "environmental_release_mcm": 10.0, "drinking_reserve_mcm": 5.0,
     "release_limit_mcm": 18.0, "status": "demonstration"},
]

NODES = [
    {"id": "krishna-demo", "type": "reservoir", "name": "Demo Krishna reservoir", "coordinates": [79.58, 16.25]},
    {"id": "godavari-demo", "type": "reservoir", "name": "Demo Godavari reservoir", "coordinates": [81.18, 17.45]},
    {"id": "krishna-main", "type": "river", "name": "Demo Krishna channel", "coordinates": [80.10, 16.70]},
    {"id": "transfer-link", "type": "transfer", "name": "Demo inter-basin transfer link", "coordinates": [80.00, 17.00]},
    {"id": "village-head", "type": "village", "name": "Demo Head-reach village", "coordinates": [80.27, 16.82]},
    {"id": "village-mid", "type": "village", "name": "Demo Mid-reach village", "coordinates": [80.52, 16.60]},
    {"id": "village-tail", "type": "village", "name": "Demo Tail-end village", "coordinates": [80.82, 16.39]},
    {"id": "village-godavari", "type": "village", "name": "Demo Godavari command village", "coordinates": [81.06, 17.21]},
]

# Directed links only. Units are MCM per illustrative allocation period.
EDGES = [
    {"id": "k-river", "from": "krishna-demo", "to": "krishna-main", "kind": "river", "capacity_mcm": 22.0, "loss_fraction": 0.03, "status": "open"},
    {"id": "k-head", "from": "krishna-main", "to": "village-head", "kind": "canal", "capacity_mcm": 12.0, "loss_fraction": 0.04, "status": "open"},
    {"id": "k-mid", "from": "krishna-main", "to": "village-mid", "kind": "branch canal", "capacity_mcm": 11.0, "loss_fraction": 0.06, "status": "open"},
    {"id": "k-tail", "from": "krishna-main", "to": "village-tail", "kind": "branch canal", "capacity_mcm": 8.0, "loss_fraction": 0.10, "status": "open"},
    {"id": "g-local", "from": "godavari-demo", "to": "village-godavari", "kind": "canal", "capacity_mcm": 10.0, "loss_fraction": 0.05, "status": "open"},
    {"id": "g-transfer", "from": "godavari-demo", "to": "transfer-link", "kind": "inter-basin transfer", "capacity_mcm": 6.0, "loss_fraction": 0.08, "status": "seasonal review required"},
    {"id": "transfer-to-k", "from": "transfer-link", "to": "krishna-main", "kind": "inter-basin transfer", "capacity_mcm": 6.0, "loss_fraction": 0.03, "status": "seasonal review required"},
]

VILLAGES = [
    {"id": "village-head", "name": "Demo Head-reach village", "district": "Demo District West", "mandal": "Demo Mandal A",
     "coordinates": [80.27, 16.82], "area_ha": 1400.0, "crop": "rice", "stage": "mid_season", "kc": 1.15,
     "demand_mcm": 8.0, "rainfall_mm": 72.0, "soil_moisture_pct": 28.0, "groundwater_status": "moderate", "current_allocation_mcm": 5.0,
     "main_source": "krishna-demo", "connected": True, "priority": 1.0},
    {"id": "village-mid", "name": "Demo Mid-reach village", "district": "Demo District West", "mandal": "Demo Mandal B",
     "coordinates": [80.52, 16.60], "area_ha": 950.0, "crop": "cotton", "stage": "mid_season", "kc": 1.10,
     "demand_mcm": 7.0, "rainfall_mm": 54.0, "soil_moisture_pct": 22.0, "groundwater_status": "low", "current_allocation_mcm": 3.4,
     "main_source": "krishna-demo", "connected": True, "priority": 1.0},
    {"id": "village-tail", "name": "Demo Tail-end village", "district": "Demo District West", "mandal": "Demo Mandal B",
     "coordinates": [80.82, 16.39], "area_ha": 720.0, "crop": "groundnut", "stage": "late_season", "kc": 0.75,
     "demand_mcm": 5.0, "rainfall_mm": 48.0, "soil_moisture_pct": 16.0, "groundwater_status": "low", "current_allocation_mcm": 1.8,
     "main_source": "krishna-demo", "connected": True, "priority": 1.15},
    {"id": "village-godavari", "name": "Demo Godavari command village", "district": "Demo District East", "mandal": "Demo Mandal C",
     "coordinates": [81.06, 17.21], "area_ha": 1100.0, "crop": "maize", "stage": "mid_season", "kc": 1.20,
     "demand_mcm": 6.0, "rainfall_mm": 85.0, "soil_moisture_pct": 31.0, "groundwater_status": "moderate", "current_allocation_mcm": 3.7,
     "main_source": "godavari-demo", "connected": True, "priority": 1.0},
    {"id": "village-unconnected", "name": "Demo Unconnected village", "district": "Demo District East", "mandal": "Demo Mandal D",
     "coordinates": [81.45, 16.94], "area_ha": 500.0, "crop": "pulses", "stage": "mid_season", "kc": 0.90,
     "demand_mcm": 2.0, "rainfall_mm": None, "soil_moisture_pct": None, "groundwater_status": "unknown", "current_allocation_mcm": 0.0,
     "main_source": None, "connected": False, "priority": 1.0},
]

CROP_KC = {
    "rice": {"initial": 1.05, "development": 1.15, "mid_season": 1.20, "late_season": 0.75},
    "cotton": {"initial": 0.35, "development": 0.70, "mid_season": 1.10, "late_season": 0.70},
    "groundnut": {"initial": 0.40, "development": 0.75, "mid_season": 1.05, "late_season": 0.60},
    "maize": {"initial": 0.30, "development": 0.80, "mid_season": 1.20, "late_season": 0.60},
    "sugarcane": {"initial": 0.40, "development": 0.80, "mid_season": 1.25, "late_season": 0.75},
    "pulses": {"initial": 0.40, "development": 0.70, "mid_season": 1.05, "late_season": 0.50},
}

SENSORS = [
    {"id": "demo-pz-01", "type": "piezometer", "village_id": "village-tail", "last_received": "2026-11-28T08:00:00+05:30", "value": 14.2, "unit": "m below ground level", "status": "online"},
    {"id": "demo-flow-01", "type": "canal flow meter", "village_id": "village-mid", "last_received": "2026-11-28T07:45:00+05:30", "value": 3.8, "unit": "m³/s", "status": "online"},
    {"id": "demo-rain-01", "type": "rain gauge", "village_id": "village-head", "last_received": "2026-11-28T07:30:00+05:30", "value": 1.4, "unit": "mm/day", "status": "stale"},
]
