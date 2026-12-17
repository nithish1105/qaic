import csv
import io
import json
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated
from xml.sax.saxutils import escape as xml_escape
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, text
from sqlalchemy.orm import Session

load_dotenv()

from .database import Base, SessionLocal, engine, get_db
from .demo_data import DATASET_NOTICE, EDGES, NODES, SENSORS, SOURCES, VILLAGES
from .demo_data import CROP_KC
from . import models
from .network import availability, network_summary, village_path
from .optimizer import describe_qubo, solve_classical, solve_qaoa
from .schemas import (AssistantMessage, DecisionRequest, DemandRequest, LoginRequest,
                      CropCoefficientUpdate, CropCreate, ET0Request, InterbasinRequest, OptimizationRequest, RegisterRequest, SensorInput)
from .security import create_token, decode_token, hash_password, verify_password
from .water import crop_demand, fao56_reference_et0

APP_ENV = os.getenv("APP_ENV", "development")
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "./uploads")).resolve()
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "10")) * 1_000_000
ALLOWED_FILES = {".pdf", ".png", ".jpg", ".jpeg"}
DATA_NOTICE_HEADER = "DEMONSTRATION DATA - illustrative values and routes, not operational guidance"
@asynccontextmanager
async def lifespan(_app: FastAPI):
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    _seed()
    yield


app = FastAPI(title="Q-WATER AP API", version="0.1.0", description="Water allocation decision support API. Demonstration data are explicitly labelled.", lifespan=lifespan)
origins = [item.strip() for item in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:3001").split(",") if item.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False, allow_methods=["GET", "POST", "PATCH"], allow_headers=["Authorization", "Content-Type"])
bearer = HTTPBearer(auto_error=False)
request_windows: dict[str, list[float]] = defaultdict(list)


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    now = time.time()
    key = request.client.host if request.client else "unknown"
    window = [t for t in request_windows[key] if now - t < 60]
    limit = 20 if request.url.path.endswith("/auth/login") else 120
    if len(window) >= limit:
        return Response(status_code=429, content='{"detail":"Rate limit exceeded"}', media_type="application/json")
    window.append(now)
    request_windows[key] = window
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), geolocation=(), microphone=(self)"
    if APP_ENV == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


def _record_audit(db: Session, actor_id: int | None, action: str, entity_type: str, entity_id: str, details: dict | None = None):
    db.add(models.AuditLog(actor_id=actor_id, action=action, entity_type=entity_type, entity_id=str(entity_id), details=details or {}))


def _notify(db: Session, user_id: int, category: str, title: str, body: str):
    db.add(models.Notification(user_id=user_id, category=category, title=title, body=body))


def _seed():
    if APP_ENV == "production":
        raise RuntimeError("Production serving is blocked until verified data, identity, and storage adapters replace demonstration providers")
    Base.metadata.create_all(bind=engine)
    if engine.dialect.name == "postgresql":
        _seed_postgres_demo_geography()
    admin_email = os.getenv("SEED_ADMIN_EMAIL", "admin@qwaterap-demo.com").lower()
    farmer_email = os.getenv("SEED_FARMER_EMAIL", "farmer@qwaterap-demo.com").lower()
    admin_password = os.getenv("SEED_ADMIN_PASSWORD", "DemoAdmin!ChangeMe2026")
    farmer_password = os.getenv("SEED_FARMER_PASSWORD", "DemoFarmer!ChangeMe2026")
    with SessionLocal() as db:
        if not db.scalar(select(models.User).where(models.User.email == admin_email)):
            db.add(models.User(email=admin_email, password_hash=hash_password(admin_password), role="admin"))
        if not db.scalar(select(models.User).where(models.User.email == farmer_email)):
            db.add(models.User(email=farmer_email, password_hash=hash_password(farmer_password), role="farmer", village_id="village-tail"))
        for code, coefficients in CROP_KC.items():
            if not db.scalar(select(models.CropType).where(models.CropType.code == code)):
                db.add(models.CropType(code=code, name=code.replace("_", " ").title(), kc_coefficients=coefficients,
                                       source_reference="Demonstration coefficient configuration; validate against FAO-56 and approved local crop calendars",
                                       source_version="demo-v1"))
        db.commit()


def _seed_postgres_demo_geography():
    """Create the clearly labelled demo rows in the normalized PostGIS schema once."""
    with engine.begin() as conn:
        if conn.execute(text("SELECT count(*) FROM villages")).scalar_one():
            return
        districts = {"Demo District West": "demo-west", "Demo District East": "demo-east"}
        for name, code in districts.items():
            conn.execute(text("INSERT INTO districts(code,name,source_name,data_status) VALUES(:code,:name,'Q-WATER AP demonstration seed','demonstration') ON CONFLICT(code) DO NOTHING"), {"code": code, "name": name})
        mandals = {"Demo Mandal A": ("demo-mandal-a", "demo-west"), "Demo Mandal B": ("demo-mandal-b", "demo-west"),
                   "Demo Mandal C": ("demo-mandal-c", "demo-east"), "Demo Mandal D": ("demo-mandal-d", "demo-east")}
        for name, (code, district) in mandals.items():
            conn.execute(text("INSERT INTO mandals(code,name,district_id,source_name,data_status) VALUES(:code,:name,(SELECT id FROM districts WHERE code=:district),'Q-WATER AP demonstration seed','demonstration') ON CONFLICT(code) DO NOTHING"), {"code": code, "name": name, "district": district})
        for village in VILLAGES:
            district = "demo-west" if village["district"].endswith("West") else "demo-east"
            mandal = next(code for name, (code, d) in mandals.items() if name == village["mandal"])
            conn.execute(text("""INSERT INTO villages(code,name,mandal_id,district_id,centroid,source_name,data_status)
                VALUES(:code,:name,(SELECT id FROM mandals WHERE code=:mandal),(SELECT id FROM districts WHERE code=:district),
                ST_SetSRID(ST_MakePoint(:lon,:lat),4326),'Q-WATER AP demonstration seed','demonstration') ON CONFLICT(code) DO NOTHING"""),
                {"code": village["id"], "name": village["name"], "mandal": mandal, "district": district,
                 "lon": village["coordinates"][0], "lat": village["coordinates"][1]})
        for source in SOURCES:
            node = next(n for n in NODES if n["id"] == source["id"])
            conn.execute(text("""INSERT INTO water_sources(code,name,basin,source_type,location,operational_status,data_source,quality_status)
                VALUES(:code,:name,:basin,'reservoir',ST_SetSRID(ST_MakePoint(:lon,:lat),4326),'demonstration','Q-WATER AP demonstration seed','demonstration') ON CONFLICT(code) DO NOTHING"""),
                {"code": source["id"], "name": source["name"], "basin": source["basin"], "lon": node["coordinates"][0], "lat": node["coordinates"][1]})
            conn.execute(text("""INSERT INTO reservoirs(source_id,storage_mcm,minimum_reserve_mcm,drinking_reserve_mcm,environmental_release_mcm,release_limit_mcm,measurement_source)
                SELECT id,:storage,:reserve,:drinking,:environmental,:release,'illustrative seed values' FROM water_sources WHERE code=:code ON CONFLICT(source_id) DO NOTHING"""),
                {"code": source["id"], "storage": source["storage_mcm"], "reserve": source["minimum_reserve_mcm"],
                 "drinking": source["drinking_reserve_mcm"], "environmental": source["environmental_release_mcm"], "release": source["release_limit_mcm"]})
        for edge in EDGES:
            if edge["kind"] == "river":
                conn.execute(text("INSERT INTO rivers(code,name,basin,status) VALUES(:code,:name,'Krishna','demonstration') ON CONFLICT(code) DO NOTHING"), {"code": edge["id"], "name": "Demo Krishna channel"})
            else:
                conn.execute(text("""INSERT INTO canals(code,name,canal_type,capacity_mcm,loss_fraction,status)
                    VALUES(:code,:name,:kind,:capacity,:loss,:status) ON CONFLICT(code) DO NOTHING"""),
                    {"code": edge["id"], "name": edge["id"], "kind": edge["kind"], "capacity": edge["capacity_mcm"], "loss": edge["loss_fraction"], "status": edge["status"]})
            from_source = edge["from"] in {s["id"] for s in SOURCES}
            to_source = edge["to"] in {s["id"] for s in SOURCES}
            to_village = edge["to"] in {v["id"] for v in VILLAGES}
            conn.execute(text("""INSERT INTO network_edges(code,from_source_id,from_node_code,to_source_id,to_village_id,to_node_code,
                river_id,canal_id,edge_type,capacity_mcm,loss_fraction,operational_status)
                VALUES(:code,CASE WHEN :from_source THEN (SELECT id FROM water_sources WHERE code=:from_code) END,
                CASE WHEN :from_source THEN NULL ELSE :from_code END,
                CASE WHEN :to_source THEN (SELECT id FROM water_sources WHERE code=:to_code) END,
                CASE WHEN :to_village THEN (SELECT id FROM villages WHERE code=:to_code) END,
                CASE WHEN :to_source OR :to_village THEN NULL ELSE :to_code END,
                (SELECT id FROM rivers WHERE code=:code),(SELECT id FROM canals WHERE code=:code),:kind,:capacity,:loss,:status)
                ON CONFLICT(code) DO NOTHING"""),
                {"code": edge["id"], "from_source": from_source, "from_code": edge["from"], "to_source": to_source,
                 "to_village": to_village, "to_code": edge["to"], "kind": edge["kind"], "capacity": edge["capacity_mcm"],
                 "loss": edge["loss_fraction"], "status": edge["status"]})


def current_user(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)], db: Session = Depends(get_db)):
    if not credentials:
        raise HTTPException(401, "Authentication required")
    token = decode_token(credentials.credentials)
    user = db.get(models.User, int(token["sub"]))
    if not user or not user.active or user.role != token.get("role"):
        raise HTTPException(401, "Session user is unavailable")
    return user


def require_admin(user: models.User = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(403, "Administrator role required")
    return user


def _iso(value):
    return value.isoformat() if value else None


def _village(village_id: str):
    value = next((v for v in VILLAGES if v["id"] == village_id), None)
    if not value:
        raise HTTPException(404, "Village not found")
    return value


def _public_request(req: models.ReallocationRequest):
    return {"tracking_id": req.tracking_id, "village_id": req.village_id, "village_name": _village(req.village_id)["name"],
            "requested_mcm": req.requested_mcm, "reason": req.reason, "status": req.status,
            "document_name": req.document_name, "extracted_fields": req.extracted_fields,
            "evidence_assessment": req.evidence_assessment, "decision_reason": req.decision_reason,
            "created_at": _iso(req.created_at), "updated_at": _iso(req.updated_at)}


def _extract_fields(text: str):
    patterns = {"ph": r"\bpH\b\s*[:=]?\s*(\d+(?:\.\d+)?)", "electrical_conductivity_ds_m": r"\bEC\b\s*[:=]?\s*(\d+(?:\.\d+)?)",
                "organic_carbon_pct": r"organic carbon\s*[:=]?\s*(\d+(?:\.\d+)?)", "nitrogen_kg_ha": r"nitrogen\s*[:=]?\s*(\d+(?:\.\d+)?)",
                "phosphorus_kg_ha": r"phosphorus\s*[:=]?\s*(\d+(?:\.\d+)?)", "potassium_kg_ha": r"potassium\s*[:=]?\s*(\d+(?:\.\d+)?)"}
    fields = {}
    for name, pattern in patterns.items():
        match = re.search(pattern, text, flags=re.I)
        if not match:
            continue
        value = float(match.group(1))
        limits = (0, 14) if name == "ph" else (0, 100) if name == "electrical_conductivity_ds_m" else (0, 2000)
        fields[name] = {"value": value, "valid": limits[0] <= value <= limits[1], "range": list(limits)}
    valid_count = sum(v["valid"] for v in fields.values())
    invalid_count = sum(not v["valid"] for v in fields.values())
    assessment = "supported" if valid_count >= 3 and invalid_count == 0 else "partially supported" if valid_count >= 1 else "insufficient evidence"
    return fields, assessment


@app.get("/health")
def health():
    return {"status": "ok", "environment": APP_ENV, "data_mode": "demonstration"}


@app.post("/api/v1/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(models.User).where(models.User.email == payload.email.lower()))
    if not user or not verify_password(payload.password, user.password_hash) or not user.active:
        raise HTTPException(401, "Email or password is incorrect")
    _record_audit(db, user.id, "login_succeeded", "user", user.id)
    db.commit()
    return {"access_token": create_token(user.id, user.role), "token_type": "bearer", "role": user.role,
            "user": {"id": user.id, "email": user.email, "role": user.role, "village_id": user.village_id}}


@app.post("/api/v1/auth/register", status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    _village(payload.village_id)
    if db.scalar(select(models.User).where(models.User.email == payload.email.lower())):
        raise HTTPException(409, "An account already exists for this email")
    user = models.User(email=payload.email.lower(), password_hash=hash_password(payload.password), role="farmer", village_id=payload.village_id)
    db.add(user); db.flush()
    _record_audit(db, user.id, "farmer_registered", "user", user.id, {"village_id": user.village_id})
    db.commit()
    return {"id": user.id, "email": user.email, "role": user.role, "village_id": user.village_id}


@app.get("/api/v1/auth/register-options")
def registration_options():
    return [{"id": v["id"], "name": v["name"], "district": v["district"], "mandal": v["mandal"]} for v in VILLAGES]


@app.get("/api/v1/auth/me")
def me(user: models.User = Depends(current_user)):
    return {"id": user.id, "email": user.email, "role": user.role, "village_id": user.village_id}


@app.get("/api/v1/dashboard")
def dashboard(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    pending_count = len(db.scalars(select(models.ReallocationRequest).where(models.ReallocationRequest.status == "pending")).all())
    data = availability(False)
    if user.role == "farmer":
        if not user.village_id:
            raise HTTPException(403, "Farmer account is not assigned to a village")
        v = _village(user.village_id)
        route = village_path(v)
        return {"dataset_notice": DATASET_NOTICE, "role": "farmer", "village": v,
                "available_mcm": round(min(route["delivered_capacity_mcm"], v["demand_mcm"]) if route else 0, 2),
                "allocation_mcm": v["current_allocation_mcm"], "demand_mcm": v["demand_mcm"],
                "deficit_mcm": round(max(0, v["demand_mcm"] - v["current_allocation_mcm"]), 2),
                "requests": [_public_request(r) for r in db.scalars(select(models.ReallocationRequest).where(models.ReallocationRequest.user_id == user.id).order_by(models.ReallocationRequest.created_at.desc())).all()]}
    connected = [v for v in data if v["reachable"]]
    demand_total = sum(v["demand_mcm"] for v in data)
    supply_est = sum(min(s["release_limit_mcm"], s["storage_mcm"] - s["minimum_reserve_mcm"] - s["environmental_release_mcm"] - s["drinking_reserve_mcm"]) for s in SOURCES)
    network_solution = solve_classical(False)
    allocations = [v["current_allocation_mcm"] for v in data]
    stress = [{"name": v["name"], "village_id": v["id"], "stress_pct": round(max(0, 100 * (1 - v["current_allocation_mcm"] / v["demand_mcm"])), 1)} for v in data]
    return {"dataset_notice": DATASET_NOTICE, "role": "admin", "districts_monitored": len({v["district"] for v in VILLAGES}),
            "connected_villages": len(connected), "total_villages": len(VILLAGES), "active_sources": len(SOURCES),
            "available_water_mcm": round(supply_est, 2), "estimated_demand_mcm": round(demand_total, 2),
            "water_deficit_mcm": network_solution["total_shortage_mcm"], "pending_requests": pending_count,
            "sensors_online": sum(s["status"] == "online" for s in SENSORS), "sensors_total": len(SENSORS),
            "current_allocation_mcm": round(sum(allocations), 2), "village_stress": stress,
            "water_by_district": [{"district": d, "demand_mcm": round(sum(v["demand_mcm"] for v in VILLAGES if v["district"] == d), 2),
                                    "allocation_mcm": round(sum(v["current_allocation_mcm"] for v in VILLAGES if v["district"] == d), 2)} for d in sorted({v["district"] for v in VILLAGES})]}


@app.get("/api/v1/network")
def network(user: models.User = Depends(current_user)):
    value = network_summary()
    if user.role == "farmer":
        value["villages"] = [v for v in value["villages"] if v["id"] == user.village_id]
        value["sources"] = [s for s in value["sources"] if any(v["main_source"] == s["id"] for v in value["villages"])]
        village_ids = {v["id"] for v in value["villages"]}
        source_ids = {s["id"] for s in value["sources"]}
        adjacency: dict[str, set[str]] = {}
        reverse_adjacency: dict[str, set[str]] = {}
        for edge in value["edges"]:
            adjacency.setdefault(edge["from"], set()).add(edge["to"])
            reverse_adjacency.setdefault(edge["to"], set()).add(edge["from"])

        def reachable(start_nodes: set[str], graph: dict[str, set[str]]) -> set[str]:
            visited = set(start_nodes)
            pending = list(start_nodes)
            while pending:
                current = pending.pop()
                for neighbour in graph.get(current, set()):
                    if neighbour not in visited:
                        visited.add(neighbour)
                        pending.append(neighbour)
            return visited

        from_source = reachable(source_ids, adjacency)
        to_village = reachable(village_ids, reverse_adjacency)
        value["edges"] = [e for e in value["edges"] if e["from"] in from_source and e["to"] in to_village]
        allowed = village_ids | source_ids | {e["from"] for e in value["edges"]} | {e["to"] for e in value["edges"]}
    else:
        allowed = {n["id"] for n in NODES}
    value["nodes"] = [n for n in NODES if n["id"] in allowed]
    return value


@app.get("/api/v1/villages")
def villages(user: models.User = Depends(current_user)):
    return VILLAGES if user.role == "admin" else [_village(user.village_id)]


@app.get("/api/v1/villages/{village_id}")
def village_detail(village_id: str, user: models.User = Depends(current_user)):
    if user.role != "admin" and village_id != user.village_id:
        raise HTTPException(403, "Farmers can only view their assigned village")
    v = _village(village_id)
    path = village_path(v)
    return {**v, "path": path, "available_mcm": round(min(path["delivered_capacity_mcm"], v["demand_mcm"]) if path else 0, 3),
            "water_deficit_mcm": round(max(0, v["demand_mcm"] - v["current_allocation_mcm"]), 3), "dataset_notice": DATASET_NOTICE}


@app.post("/api/v1/demand/calculate")
def calculate_demand(payload: DemandRequest, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        crop = db.scalar(select(models.CropType).where(models.CropType.code == payload.crop.lower()))
        kc = crop.kc_coefficients.get(payload.growth_stage) if crop else None
        if crop and kc is None:
            raise ValueError(f"No configured coefficient for growth stage '{payload.growth_stage}'")
        return crop_demand(payload.area_ha, payload.crop, payload.growth_stage, payload.et0_mm_day, payload.period_days,
                           payload.rainfall_mm, payload.irrigation_efficiency, payload.effective_rain_mm, kc)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/v1/crops")
def crops(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(models.CropType).order_by(models.CropType.name)).all()
    return [{"code": c.code, "name": c.name, "coefficients": c.kc_coefficients,
             "source_reference": c.source_reference, "source_version": c.source_version,
             "notice": "Demonstration coefficients require local agronomic validation"} for c in rows]


@app.patch("/api/v1/admin/crops/{crop_code}")
def update_crop_coefficients(crop_code: str, payload: CropCoefficientUpdate, user: models.User = Depends(require_admin), db: Session = Depends(get_db)):
    crop = db.scalar(select(models.CropType).where(models.CropType.code == crop_code.lower()))
    if not crop:
        raise HTTPException(404, "Crop configuration not found")
    stages = {"initial", "development", "mid_season", "late_season"}
    if set(payload.coefficients) != stages or any(value < 0 or value > 2.5 for value in payload.coefficients.values()):
        raise HTTPException(422, "Provide initial, development, mid_season, and late_season coefficients from 0 to 2.5")
    previous = crop.kc_coefficients
    crop.kc_coefficients = payload.coefficients
    crop.source_reference = payload.source_reference.strip()
    crop.source_version = payload.source_version.strip()
    _record_audit(db, user.id, "crop_coefficients_updated", "crop_type", crop.code,
                  {"previous": previous, "coefficients": payload.coefficients, "source_reference": payload.source_reference, "source_version": payload.source_version})
    db.commit()
    return {"code": crop.code, "name": crop.name, "coefficients": crop.kc_coefficients, "source_reference": crop.source_reference,
            "source_version": crop.source_version, "notice": "Updated configuration; local agronomic approval is still required."}


@app.post("/api/v1/admin/crops", status_code=201)
def add_crop(payload: CropCreate, user: models.User = Depends(require_admin), db: Session = Depends(get_db)):
    stages = {"initial", "development", "mid_season", "late_season"}
    if set(payload.coefficients) != stages or any(value < 0 or value > 2.5 for value in payload.coefficients.values()):
        raise HTTPException(422, "Provide initial, development, mid_season, and late_season coefficients from 0 to 2.5")
    if db.scalar(select(models.CropType).where(models.CropType.code == payload.code)):
        raise HTTPException(409, "Crop code already exists")
    crop = models.CropType(code=payload.code, name=payload.name, kc_coefficients=payload.coefficients,
                           source_reference=payload.source_reference.strip(), source_version=payload.source_version.strip())
    db.add(crop); db.flush()
    _record_audit(db, user.id, "crop_created", "crop_type", crop.code, {"source_reference": payload.source_reference, "source_version": payload.source_version})
    db.commit()
    return {"code": crop.code, "name": crop.name, "coefficients": crop.kc_coefficients, "source_reference": crop.source_reference, "source_version": crop.source_version}


@app.post("/api/v1/demand/et0")
def calculate_et0(payload: ET0Request, user: models.User = Depends(current_user)):
    required = ["tmean_c", "net_radiation_mj_m2_day", "wind_2m_m_s", "vapor_pressure_deficit_kpa", "delta_kpa_c", "gamma_kpa_c"]
    try:
        value = fao56_reference_et0(*(getattr(payload, k) for k in required), payload.soil_heat_flux_mj_m2_day)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"et0_mm_day": value, "method": "FAO-56 Penman–Monteith", "inputs": payload.model_dump(), "data_status": "provided by caller; not independently verified"}


@app.get("/api/v1/sensors")
def sensors(user: models.User = Depends(current_user)):
    items = SENSORS
    if user.role == "farmer":
        items = [s for s in SENSORS if s["village_id"] == user.village_id]
    return {"items": items, "notice": "Demonstration measurements. Groundwater level observations do not directly measure daily recharge."}


@app.post("/api/v1/sensors/observations", status_code=201)
def ingest_sensor(payload: SensorInput, user: models.User = Depends(require_admin), db: Session = Depends(get_db)):
    if payload.village_id:
        _village(payload.village_id)
    observed_at = datetime.fromisoformat(payload.observed_at) if payload.observed_at else datetime.now(timezone.utc)
    row = models.SensorObservation(device_id=payload.device_id, observation_type=payload.observation_type, value=payload.value,
                                   unit=payload.unit, village_id=payload.village_id, observed_at=observed_at, source="admin_ingest")
    db.add(row); db.flush()
    _record_audit(db, user.id, "sensor_observation_ingested", "sensor_observation", row.id, {"device_id": payload.device_id})
    db.commit()
    return {"id": row.id, "device_id": row.device_id, "value": row.value, "unit": row.unit, "observed_at": _iso(row.observed_at),
            "recharge_volume_m3": None, "recharge_notice": "A water-level reading is not a direct daily recharge measurement."}


@app.get("/api/v1/requests")
def list_requests(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    statement = select(models.ReallocationRequest).order_by(models.ReallocationRequest.created_at.desc())
    if user.role != "admin":
        statement = statement.where(models.ReallocationRequest.user_id == user.id)
    return [_public_request(r) for r in db.scalars(statement).all()]


@app.post("/api/v1/requests", status_code=201)
async def submit_request(requested_mcm: Annotated[float, Form(gt=0, le=100)], reason: Annotated[str, Form(min_length=5, max_length=1000)],
                         file: UploadFile | None = File(default=None), user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != "farmer" or not user.village_id:
        raise HTTPException(403, "Only an assigned farmer can submit a reallocation request")
    doc_path, doc_name, text = None, None, ""
    if file:
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in ALLOWED_FILES or file.content_type not in {"application/pdf", "image/png", "image/jpeg"}:
            raise HTTPException(415, "Upload a PDF, PNG, or JPEG soil report")
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"File exceeds {MAX_UPLOAD_BYTES // 1_000_000} MB")
        valid_magic = (suffix == ".pdf" and data.startswith(b"%PDF")) or (suffix == ".png" and data.startswith(b"\x89PNG\r\n\x1a\n")) or (suffix in {".jpg", ".jpeg"} and data.startswith(b"\xff\xd8\xff"))
        if not valid_magic:
            raise HTTPException(415, "File content does not match its declared type")
        doc_name = Path(file.filename or "soil-report" + suffix).name[:255]
        target = UPLOAD_DIR / (uuid.uuid4().hex + suffix)
        target.write_bytes(data)
        doc_path = str(target)
        try:
            if suffix == ".pdf":
                from pypdf import PdfReader
                text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
            else:
                import pytesseract
                from PIL import Image
                text = pytesseract.image_to_string(Image.open(io.BytesIO(data)))
        except Exception:
            text = ""
    fields, assessment = _extract_fields(text)
    tracking = "QW-" + uuid.uuid4().hex[:10].upper()
    row = models.ReallocationRequest(tracking_id=tracking, user_id=user.id, village_id=user.village_id,
                                     requested_mcm=requested_mcm, reason=reason.strip(), status="pending",
                                     document_name=doc_name, document_path=doc_path, ocr_text=text[:50000],
                                     extracted_fields=fields, evidence_assessment=assessment)
    db.add(row); db.flush()
    _record_audit(db, user.id, "reallocation_request_submitted", "reallocation_request", tracking,
                  {"village_id": user.village_id, "requested_mcm": requested_mcm, "document_uploaded": bool(file)})
    _notify(db, user.id, "request", "Request submitted", f"Your request {tracking} was submitted for administrative review.")
    for administrator in db.scalars(select(models.User).where(models.User.role == "admin", models.User.active.is_(True))).all():
        _notify(db, administrator.id, "request", "Farmer request needs review", f"Request {tracking} for {_village(user.village_id)['name']} is pending.")
    db.commit()
    return _public_request(row)


@app.get("/api/v1/requests/{tracking_id}/document")
def get_request_document(tracking_id: str, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(models.ReallocationRequest).where(models.ReallocationRequest.tracking_id == tracking_id))
    if not row:
        raise HTTPException(404, "Request not found")
    if user.role != "admin" and row.user_id != user.id:
        raise HTTPException(403, "You cannot access this document")
    if not row.document_path or not Path(row.document_path).is_file():
        raise HTTPException(404, "No uploaded document is available")
    return FileResponse(row.document_path, filename=row.document_name or "soil-report", media_type="application/octet-stream")


@app.patch("/api/v1/requests/{tracking_id}/decision")
def decide_request(tracking_id: str, payload: DecisionRequest, user: models.User = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.scalar(select(models.ReallocationRequest).where(models.ReallocationRequest.tracking_id == tracking_id))
    if not row:
        raise HTTPException(404, "Request not found")
    if row.status not in {"pending", "information_requested"}:
        raise HTTPException(409, "This request has already received a final decision")
    row.status = payload.decision
    row.decision_reason = payload.reason.strip()
    _record_audit(db, user.id, "reallocation_request_decided", "reallocation_request", tracking_id,
                  {"decision": payload.decision, "reason": payload.reason.strip()})
    _notify(db, row.user_id, "request", "Request status updated", f"Request {tracking_id} is {payload.decision.replace('_', ' ')}. {payload.reason.strip()}")
    db.commit(); db.refresh(row)
    return _public_request(row)


@app.get("/api/v1/notifications")
def notifications(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(models.Notification).where(models.Notification.user_id == user.id)
                      .order_by(models.Notification.created_at.desc()).limit(100)).all()
    return [{"id": n.id, "category": n.category, "title": n.title, "body": n.body,
             "read": n.read_at is not None, "created_at": _iso(n.created_at)} for n in rows]


@app.patch("/api/v1/notifications/{notification_id}/read")
def mark_notification_read(notification_id: int, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(models.Notification).where(models.Notification.id == notification_id, models.Notification.user_id == user.id))
    if not row:
        raise HTTPException(404, "Notification not found")
    if row.read_at is None:
        row.read_at = datetime.now(timezone.utc)
        db.commit()
    return {"id": row.id, "read": True, "read_at": _iso(row.read_at)}


def _optimization_villages(ids: list[str] | None, db: Session):
    chosen = [v.copy() for v in VILLAGES if ids is None or v["id"] in ids]
    if ids and len(chosen) != len(set(ids)):
        raise HTTPException(422, "Unknown village id in optimization scope")
    approved = db.scalars(select(models.ReallocationRequest).where(models.ReallocationRequest.status == "approved")).all()
    for req in approved:
        village = next((v for v in chosen if v["id"] == req.village_id), None)
        if village:
            village["demand_mcm"] += req.requested_mcm
            village.setdefault("approved_request_ids", []).append(req.tracking_id)
    return chosen


@app.post("/api/v1/optimization/run", status_code=201)
def optimization_run(payload: OptimizationRequest, user: models.User = Depends(require_admin), db: Session = Depends(get_db)):
    selected_villages = _optimization_villages(payload.village_ids, db)
    inputs = {"method": payload.method, "include_transfer": payload.include_transfer, "villages": selected_villages,
              "source_reserves": SOURCES, "network_edges": EDGES, "qubo_penalty": payload.qubo_penalty,
              "source_availability_factor": payload.source_availability_factor, "demo_notice": DATASET_NOTICE}
    results = {}
    if payload.method in {"classical", "both"}:
        results["classical"] = solve_classical(payload.include_transfer, selected_villages, payload.source_availability_factor)
    if payload.method in {"qaoa", "both"}:
        try:
            results["qubo"] = describe_qubo(payload.include_transfer, selected_villages, payload.qubo_penalty, payload.source_availability_factor)
            results["qaoa"] = solve_qaoa(payload.include_transfer, selected_villages, payload.qaoa_reps, payload.qaoa_maxiter,
                                         penalty=payload.qubo_penalty, availability_factor=payload.source_availability_factor)
        except (RuntimeError, ValueError) as exc:
            results["qaoa_status"] = "unavailable_or_instance_limit"
            results["qaoa_message"] = str(exc)
    run_id = "RUN-" + uuid.uuid4().hex[:12].upper()
    run = models.OptimizationRun(run_id=run_id, actor_id=user.id, method=payload.method,
                                 status="completed" if any(k in results for k in ("classical", "qaoa")) else "unavailable",
                                 input_snapshot=inputs, output_snapshot=results)
    db.add(run); db.flush()
    _record_audit(db, user.id, "optimization_run_created", "optimization_run", run_id,
                  {"method": payload.method, "include_transfer": payload.include_transfer})
    db.commit()
    return {"run_id": run_id, "created_at": _iso(run.created_at), "results": results,
            "operational_actions_issued": False, "notice": "Decision support only. Any operational action requires authorized administrative review."}


@app.post("/api/v1/interbasin/evaluate")
def evaluate_interbasin(payload: InterbasinRequest, user: models.User = Depends(require_admin), db: Session = Depends(get_db)):
    godavari = next(s for s in SOURCES if s["basin"] == "Godavari")
    transfer_capacity = min(e["capacity_mcm"] for e in EDGES if e["kind"] == "inter-basin transfer")
    robust_inflow = payload.expected_inflow_mcm * (1 - payload.inflow_uncertainty_percent / 100)
    protected_storage = max(godavari["minimum_reserve_mcm"], payload.future_storage_reserve_mcm)
    remaining_before_transfer = max(0.0, godavari["storage_mcm"] + robust_inflow - protected_storage
                                    - payload.godavari_essential_demand_mcm - payload.godavari_downstream_requirement_mcm)
    maximum_transfer = min(transfer_capacity, remaining_before_transfer, godavari["release_limit_mcm"])
    requested_gross = payload.proposed_transfer_mcm
    krishna = next(s for s in SOURCES if s["basin"] == "Krishna")
    krishna_supply = max(0.0, krishna["storage_mcm"] - krishna["minimum_reserve_mcm"] - krishna["environmental_release_mcm"] - krishna["drinking_reserve_mcm"])
    krishna_supply = min(krishna_supply, krishna["release_limit_mcm"])
    krishna_demand = sum(v["demand_mcm"] for v in VILLAGES if v["main_source"] == "krishna-demo")
    krishna_deficit_after_local = max(0.0, krishna_demand - krishna_supply + payload.krishna_downstream_requirement_mcm)
    delivered_transfer_estimate = requested_gross * 0.92 * 0.97
    feasible = requested_gross <= maximum_transfer + 1e-9 and delivered_transfer_estimate <= krishna_deficit_after_local + 1e-9
    baseline = solve_classical(include_transfer=False)
    transfer_run = solve_classical(include_transfer=True)
    _record_audit(db, user.id, "interbasin_scenario_evaluated", "interbasin_scenario", uuid.uuid4().hex[:12], payload.model_dump())
    db.commit()
    return {"scenario": "illustrative Godavari-to-Krishna transfer review", "proposed_transfer_gross_mcm": requested_gross,
            "maximum_transfer_after_Godavari_protection_mcm": round(maximum_transfer, 4),
            "transfer_infrastructure_capacity_mcm": transfer_capacity,
            "Godavari_storage_mcm": godavari["storage_mcm"], "Godavari_protected_storage_mcm": protected_storage,
            "Godavari_essential_demand_mcm": payload.godavari_essential_demand_mcm,
            "Godavari_downstream_requirement_mcm": payload.godavari_downstream_requirement_mcm,
            "conservative_expected_inflow_mcm": round(robust_inflow, 4),
            "Krishna_delivery_estimate_mcm": round(delivered_transfer_estimate, 4),
            "Krishna_deficit_screen_mcm": round(krishna_deficit_after_local, 4), "feasible_screen": feasible,
            "allocation_comparison": {"without_transfer_shortage_mcm": baseline["total_shortage_mcm"],
                                      "transfer_aware_shortage_mcm": transfer_run["total_shortage_mcm"],
                                      "transfer_aware_gross_transfer_mcm": transfer_run["transfer_gross_mcm"],
                                      "shortage_change_mcm": round(baseline["total_shortage_mcm"] - transfer_run["total_shortage_mcm"], 4)},
            "tradeoff": "Each gross transfer MCM reduces Godavari water remaining after protected users, downstream flow, and future storage; delivery is further reduced by illustrative transfer-route losses.",
            "assumptions": ["Transfer capacity and route losses are illustrative", "Inflow haircut is applied to caller-supplied expected inflow",
                            "A downstream deficit screen is not a hydraulic operating approval"],
            "operational_actions_issued": False}


@app.get("/api/v1/optimization/runs")
def optimization_runs(user: models.User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(models.OptimizationRun).order_by(models.OptimizationRun.created_at.desc()).limit(50)).all()
    return [{"run_id": r.run_id, "method": r.method, "status": r.status, "created_at": _iso(r.created_at),
             "inputs": r.input_snapshot, "results": r.output_snapshot} for r in rows]


@app.get("/api/v1/audit")
def audit_log(user: models.User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(models.AuditLog).order_by(models.AuditLog.created_at.desc()).limit(200)).all()
    return [{"id": r.id, "actor_id": r.actor_id, "action": r.action, "entity_type": r.entity_type, "entity_id": r.entity_id,
             "details": r.details, "created_at": _iso(r.created_at)} for r in rows]


@app.post("/api/v1/models/evaluate")
def model_evaluation(payload: dict, user: models.User = Depends(require_admin)):
    try:
        from .ml import evaluate_models
        return evaluate_models(payload.get("observations", []))
    except ImportError as exc:
        raise HTTPException(503, "scikit-learn is unavailable in this runtime") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/v1/assistant")
def assistant(payload: AssistantMessage, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    # Grounded replies use authorized API data and no external LLM. Text only by default;
    # browser speech APIs are an optional client-side input/output layer.
    if user.role == "farmer":
        v = _village(user.village_id)
        question = payload.message.casefold()
        if any(word in question for word in ("request", "status", "విన్నప", "అభ్యర్థన", "अनुरोध", "स्थिति", "கோரிக்கை", "நிலை")):
            rows = db.scalars(select(models.ReallocationRequest).where(models.ReallocationRequest.user_id == user.id).order_by(models.ReallocationRequest.created_at.desc())).all()
            status = rows[0].status if rows else "none"
            request_id = rows[0].tracking_id if rows else ""
            request_answers = {
                "en": f"Your latest request is {status} ({request_id})." if rows else "You have no submitted reallocation requests.",
                "te": f"మీ తాజా అదనపు నీటి అభ్యర్థన స్థితి {status} (ట్రాకింగ్ {request_id})." if rows else "మీరు ఇంకా నీటి అభ్యర్థన సమర్పించలేదు.",
                "hi": f"आपके नवीनतम अतिरिक्त पानी के अनुरोध की स्थिति {status} है (ट्रैकिंग {request_id})।" if rows else "आपने अभी तक पानी का अनुरोध नहीं भेजा है।",
                "ta": f"உங்கள் சமீபத்திய கூடுதல் நீர் கோரிக்கையின் நிலை {status} (கண்காணிப்பு {request_id})." if rows else "நீங்கள் இன்னும் நீர் கோரிக்கையைச் சமர்ப்பிக்கவில்லை.",
            }
            answer = request_answers[payload.language]
        elif any(word in question for word in ("demand", "crop", "పంట", "డిమాండ్", "फसल", "मांग", "பயிர்", "தேவை")):
            demand_answers = {
                "en": f"The demonstration crop demand for {v['name']} is {v['demand_mcm']:.2f} MCM for the configured period. Crop and weather inputs need field validation.",
                "te": f"నమూనా వ్యవసాయ కాలానికి {v['name']} పంట నీటి అవసరం {v['demand_mcm']:.2f} MCM. పంట మరియు వాతావరణ ఇన్‌పుట్‌లను క్షేత్రస్థాయిలో ధృవీకరించాలి.",
                "hi": f"निर्धारित अवधि के लिए {v['name']} की प्रदर्शन फसल जल मांग {v['demand_mcm']:.2f} MCM है। फसल और मौसम इनपुट का खेत स्तर पर सत्यापन जरूरी है।",
                "ta": f"குறிப்பிட்ட காலத்திற்கான {v['name']} பயிர் நீர் தேவை மாதிரி மதிப்பு {v['demand_mcm']:.2f} MCM. பயிர் மற்றும் வானிலை உள்ளீடுகளை களத்தில் சரிபார்க்க வேண்டும்.",
            }
            answer = demand_answers[payload.language]
        else:
            allocation_answers = {
                "en": f"{v['name']} has a demonstration allocation of {v['current_allocation_mcm']:.2f} MCM against {v['demand_mcm']:.2f} MCM demand. This is illustrative data.",
                "te": f"{v['name']} నమూనా కేటాయింపు {v['current_allocation_mcm']:.2f} MCM; పంట నీటి అవసరం {v['demand_mcm']:.2f} MCM. ఇవి ఉదాహరణ విలువలు మాత్రమే.",
                "hi": f"{v['name']} का प्रदर्शन आवंटन {v['current_allocation_mcm']:.2f} MCM है और फसल जल मांग {v['demand_mcm']:.2f} MCM है। ये केवल उदाहरण मान हैं।",
                "ta": f"{v['name']} மாதிரி ஒதுக்கீடு {v['current_allocation_mcm']:.2f} MCM; பயிர் நீர் தேவை {v['demand_mcm']:.2f} MCM. இவை எடுத்துக்காட்டு மதிப்புகள் மட்டுமே.",
            }
            answer = allocation_answers[payload.language]
    else:
        stress = sorted(VILLAGES, key=lambda v: v["current_allocation_mcm"] / max(v["demand_mcm"], 1e-9))
        gaps = ", ".join(f"{v['name']} ({100*(1-v['current_allocation_mcm']/v['demand_mcm']):.0f}%)" for v in stress[:3])
        answer = {"en": f"Highest demonstration water stress: {gaps}.",
                  "te": f"అత్యధిక నమూనా నీటి ఒత్తిడి ఉన్న గ్రామాలు: {gaps}.",
                  "hi": f"सबसे अधिक प्रदर्शन जल तनाव वाले गांव: {gaps}।",
                  "ta": f"அதிக மாதிரி நீர் அழுத்தம் உள்ள கிராமங்கள்: {gaps}."}[payload.language]
    return {"answer": answer,
            "language": payload.language, "source": "role-authorized Q-WATER API demonstration dataset", "model_prediction": False}


@app.get("/api/v1/reports/villages.csv")
def village_report(user: models.User = Depends(current_user)):
    items = VILLAGES if user.role == "admin" else [_village(user.village_id)]
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=["report_period", "generated_at_utc", "data_source", "assumptions", "village_id", "village", "district", "mandal", "demand_mcm", "current_allocation_mcm", "deficit_mcm", "connected", "main_source"])
    writer.writeheader()
    generated_at = datetime.now(timezone.utc).isoformat()
    for v in items:
        writer.writerow({"report_period": "illustrative allocation period", "generated_at_utc": generated_at,
                         "data_source": "Q-WATER AP illustrative demonstration dataset", "assumptions": "All values and routes are synthetic; no operational recommendations",
                         "village_id": v["id"], "village": v["name"], "district": v["district"], "mandal": v["mandal"],
                         "demand_mcm": v["demand_mcm"], "current_allocation_mcm": v["current_allocation_mcm"],
                         "deficit_mcm": max(0, v["demand_mcm"] - v["current_allocation_mcm"]),
                         "connected": bool(village_path(v)), "main_source": v["main_source"] or "none"})
    filename = f"qwater-villages-{datetime.now(timezone.utc).date().isoformat()}.csv"
    return StreamingResponse(iter([stream.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{filename}"', "X-Data-Notice": DATA_NOTICE_HEADER})


@app.get("/api/v1/reports/villages.pdf")
def village_report_pdf(user: models.User = Depends(current_user)):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfgen import canvas
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream, pagesize=landscape(A4))
    pdf.setTitle("Q-WATER AP demonstration village water report")
    pdf.setFont("Helvetica-Bold", 16); pdf.drawString(42, 550, "Q-WATER AP | Village water report")
    pdf.setFont("Helvetica", 9); pdf.drawString(42, 532, DATASET_NOTICE)
    pdf.drawString(42, 516, f"Generated UTC: {datetime.now(timezone.utc).isoformat()} | Period: demonstration allocation period | Units: MCM")
    y = 485
    pdf.setFont("Helvetica-Bold", 10); pdf.drawString(42, y, "Village"); pdf.drawString(310, y, "District"); pdf.drawString(475, y, "Demand"); pdf.drawString(540, y, "Allocation"); pdf.drawString(615, y, "Deficit")
    pdf.setFont("Helvetica", 9)
    items = VILLAGES if user.role == "admin" else [_village(user.village_id)]
    for v in items:
        y -= 22
        pdf.drawString(42, y, v["name"][:42]); pdf.drawString(310, y, v["district"][:25]); pdf.drawRightString(510, y, f"{v['demand_mcm']:.2f}")
        pdf.drawRightString(590, y, f"{v['current_allocation_mcm']:.2f}"); pdf.drawRightString(670, y, f"{max(0, v['demand_mcm']-v['current_allocation_mcm']):.2f}")
    pdf.showPage(); pdf.save(); stream.seek(0)
    return Response(stream.getvalue(), media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="qwater-village-report.pdf"', "X-Data-Notice": DATA_NOTICE_HEADER})


_REPORT_COLUMNS = {
    "villages": ["village_id", "village", "district", "mandal", "crop", "demand_mcm", "current_allocation_mcm", "deficit_mcm", "connected", "main_source"],
    "districts": ["district", "village_count", "demand_mcm", "current_allocation_mcm", "deficit_mcm"],
    "crops": ["crop", "village_count", "demand_mcm", "current_allocation_mcm", "deficit_mcm"],
    "stress": ["village_id", "village", "district", "mandal", "demand_mcm", "current_allocation_mcm", "deficit_mcm", "stress_pct", "connected"],
    "reservoirs": ["source_id", "source", "basin", "storage_mcm", "minimum_reserve_mcm", "drinking_reserve_mcm", "environmental_release_mcm", "release_limit_mcm", "available_release_budget_mcm", "data_status"],
    "groundwater": ["station_id", "observation_type", "village_id", "value", "unit", "observed_at", "status", "source"],
    "optimization": ["run_id", "run_method", "run_status", "run_created_at", "solver", "village_id", "village", "demand_mcm", "allocated_mcm", "shortage_mcm", "satisfaction_pct", "feasible"],
    "requests": ["tracking_id", "village_id", "village", "requested_mcm", "status", "evidence_assessment", "decision_reason", "created_at", "updated_at"],
}


def _report_dataset(report_type: str, user: models.User, db: Session):
    if report_type not in _REPORT_COLUMNS:
        raise HTTPException(404, "Report type not found")
    admin_only = {"districts", "reservoirs", "optimization"}
    if report_type in admin_only and user.role != "admin":
        raise HTTPException(403, "This report is available to authorized administrators")
    generated = datetime.now(timezone.utc).isoformat()
    assumptions = "Synthetic demonstration data; not official measurements or operational guidance."
    villages = VILLAGES if user.role == "admin" else [_village(user.village_id)]
    rows = []
    if report_type in {"villages", "stress"}:
        for v in villages:
            deficit = max(0.0, v["demand_mcm"] - v["current_allocation_mcm"])
            base = {"village_id": v["id"], "village": v["name"], "district": v["district"], "mandal": v["mandal"],
                    "demand_mcm": v["demand_mcm"], "current_allocation_mcm": v["current_allocation_mcm"], "deficit_mcm": round(deficit, 4)}
            if report_type == "villages":
                base.update({"crop": v["crop"], "connected": bool(village_path(v)), "main_source": v["main_source"] or "none"})
            else:
                base.update({"stress_pct": round(100 * deficit / v["demand_mcm"], 2) if v["demand_mcm"] else 0,
                             "connected": bool(village_path(v))})
            rows.append(base)
    elif report_type in {"districts", "crops"}:
        key = "district" if report_type == "districts" else "crop"
        grouped = defaultdict(list)
        for v in villages:
            grouped[v[key]].append(v)
        for name, group in sorted(grouped.items()):
            demand = sum(v["demand_mcm"] for v in group)
            allocation = sum(v["current_allocation_mcm"] for v in group)
            rows.append({key: name, "village_count": len(group), "demand_mcm": round(demand, 4),
                         "current_allocation_mcm": round(allocation, 4), "deficit_mcm": round(max(0, demand-allocation), 4)})
    elif report_type == "reservoirs":
        for source in SOURCES:
            budget = max(0.0, source["storage_mcm"] - source["minimum_reserve_mcm"] - source["drinking_reserve_mcm"] - source["environmental_release_mcm"])
            rows.append({"source_id": source["id"], "source": source["name"], "basin": source["basin"],
                         "storage_mcm": source["storage_mcm"], "minimum_reserve_mcm": source["minimum_reserve_mcm"],
                         "drinking_reserve_mcm": source["drinking_reserve_mcm"], "environmental_release_mcm": source["environmental_release_mcm"],
                         "release_limit_mcm": source["release_limit_mcm"], "available_release_budget_mcm": round(min(budget, source["release_limit_mcm"]), 4),
                         "data_status": source["status"]})
    elif report_type == "groundwater":
        samples = [s for s in SENSORS if user.role == "admin" or s.get("village_id") == user.village_id]
        for sensor in samples:
            rows.append({"station_id": sensor["id"], "observation_type": sensor["type"], "village_id": sensor["village_id"],
                         "value": sensor["value"], "unit": sensor["unit"], "observed_at": sensor["last_received"],
                         "status": sensor["status"], "source": "demonstration sensor feed"})
        query = select(models.SensorObservation).order_by(models.SensorObservation.observed_at.desc())
        if user.role != "admin":
            query = query.where(models.SensorObservation.village_id == user.village_id)
        for observation in db.scalars(query).all():
            rows.append({"station_id": observation.device_id, "observation_type": observation.observation_type,
                         "village_id": observation.village_id or "", "value": observation.value, "unit": observation.unit,
                         "observed_at": _iso(observation.observed_at), "status": "ingested", "source": observation.source})
    elif report_type == "optimization":
        runs = db.scalars(select(models.OptimizationRun).order_by(models.OptimizationRun.created_at.desc()).limit(200)).all()
        for run in runs:
            for method in ("classical", "qaoa"):
                result = run.output_snapshot.get(method) or {}
                for allocation in result.get("allocations", []):
                    rows.append({"run_id": run.run_id, "run_method": method, "run_status": run.status,
                                 "run_created_at": _iso(run.created_at), "solver": result.get("solver", ""),
                                 "village_id": allocation.get("village_id", ""), "village": allocation.get("village_name", ""),
                                 "demand_mcm": allocation.get("demand_mcm", 0), "allocated_mcm": allocation.get("allocated_mcm", 0),
                                 "shortage_mcm": allocation.get("shortage_mcm", 0),
                                 "satisfaction_pct": allocation.get("satisfaction_pct", 0), "feasible": result.get("feasible", False)})
    elif report_type == "requests":
        query = select(models.ReallocationRequest).order_by(models.ReallocationRequest.created_at.desc())
        if user.role != "admin":
            query = query.where(models.ReallocationRequest.user_id == user.id)
        for request_row in db.scalars(query).all():
            rows.append({"tracking_id": request_row.tracking_id, "village_id": request_row.village_id,
                         "village": _village(request_row.village_id)["name"], "requested_mcm": request_row.requested_mcm,
                         "status": request_row.status, "evidence_assessment": request_row.evidence_assessment,
                         "decision_reason": request_row.decision_reason or "", "created_at": _iso(request_row.created_at),
                         "updated_at": _iso(request_row.updated_at)})
    metadata = {"report_period": "illustrative allocation period", "generated_at_utc": generated,
                "data_source": "Q-WATER AP demonstration dataset and saved application records", "assumptions": assumptions}
    return _REPORT_COLUMNS[report_type], rows, metadata


@app.get("/api/v1/reports/{report_type}/csv")
def data_report_csv(report_type: str, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    columns, rows, metadata = _report_dataset(report_type, user, db)
    fields = list(metadata) + columns
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    def safe_cell(value):
        if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + value
        return value
    if rows:
        for row in rows:
            writer.writerow({key: safe_cell(value) for key, value in {**metadata, **row}.items()})
    else:
        writer.writerow({**metadata})
    filename = f"qwater-{report_type}-{datetime.now(timezone.utc).date().isoformat()}.csv"
    return Response(stream.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{filename}"', "X-Data-Notice": DATA_NOTICE_HEADER})


@app.get("/api/v1/reports/{report_type}/pdf")
def data_report_pdf(report_type: str, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    columns, rows, metadata = _report_dataset(report_type, user, db)
    buffer = io.BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=12*mm, rightMargin=12*mm,
                                 topMargin=12*mm, bottomMargin=12*mm, title=f"Q-WATER AP {report_type} report")
    styles = getSampleStyleSheet()
    story = [Paragraph(xml_escape(f"Q-WATER AP | {report_type.title()} report"), styles["Title"]),
             Paragraph(xml_escape(DATASET_NOTICE), styles["BodyText"]),
             Paragraph(xml_escape(f"Period: {metadata['report_period']} · Generated: {metadata['generated_at_utc']}"), styles["BodyText"]),
             Paragraph(xml_escape(f"Source: {metadata['data_source']} · Assumptions: {metadata['assumptions']}"), styles["BodyText"]),
             Spacer(1, 5*mm)]
    table_data = [[Paragraph(xml_escape(label.replace("_", " ").title()), styles["BodyText"]) for label in columns]]
    if rows:
        for row in rows:
            table_data.append([Paragraph(xml_escape(str(row.get(col, ""))), styles["BodyText"]) for col in columns])
    else:
        table_data.append([Paragraph("No records for this report period.", styles["BodyText"])] + [""] * (len(columns) - 1))
    available_width = landscape(A4)[0] - document.leftMargin - document.rightMargin
    table = Table(table_data, colWidths=[available_width / len(columns)] * len(columns), repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7eef1")),
                               ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#17354a")),
                               ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#c9d4d8")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"), ("FONTSIZE", (0, 0), (-1, -1), 6),
                               ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                               ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story.append(table)
    document.build(story)
    filename = f"qwater-{report_type}-{datetime.now(timezone.utc).date().isoformat()}.pdf"
    return Response(buffer.getvalue(), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{filename}"', "X-Data-Notice": DATA_NOTICE_HEADER})


@app.get("/api/v1/admin/users")
def users(user: models.User = Depends(require_admin), db: Session = Depends(get_db)):
    return [{"id": u.id, "email": u.email, "role": u.role, "village_id": u.village_id, "active": u.active, "created_at": _iso(u.created_at)}
            for u in db.scalars(select(models.User).order_by(models.User.id)).all()]
