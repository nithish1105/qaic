from typing import Literal
from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    village_id: str


class DemandRequest(BaseModel):
    area_ha: float = Field(gt=0, le=10_000_000)
    crop: str
    growth_stage: str
    et0_mm_day: float = Field(ge=0, le=30)
    period_days: int = Field(gt=0, le=366)
    rainfall_mm: float = Field(ge=0, le=5000)
    irrigation_efficiency: float = Field(gt=0, le=1)
    effective_rain_mm: float | None = Field(default=None, ge=0, le=5000)


class CropCoefficientUpdate(BaseModel):
    coefficients: dict[str, float]
    source_reference: str = Field(min_length=5, max_length=500)
    source_version: str = Field(min_length=2, max_length=80)


class CropCreate(CropCoefficientUpdate):
    code: str = Field(min_length=2, max_length=60, pattern=r"^[a-z][a-z0-9_-]*$")
    name: str = Field(min_length=2, max_length=100)


class ET0Request(BaseModel):
    tmean_c: float = Field(gt=-40, le=60)
    net_radiation_mj_m2_day: float = Field(ge=0, le=50)
    wind_2m_m_s: float = Field(ge=0, le=50)
    vapor_pressure_deficit_kpa: float = Field(ge=0, le=10)
    delta_kpa_c: float = Field(gt=0, le=2)
    gamma_kpa_c: float = Field(gt=0, le=1)
    soil_heat_flux_mj_m2_day: float = Field(default=0, ge=-10, le=10)


class OptimizationRequest(BaseModel):
    method: Literal["classical", "qaoa", "both"] = "both"
    include_transfer: bool = False
    village_ids: list[str] | None = None
    qaoa_reps: int = Field(default=1, ge=1, le=3)
    qaoa_maxiter: int = Field(default=30, ge=1, le=500)
    qubo_penalty: float = Field(default=100.0, gt=0, le=100000)
    source_availability_factor: float = Field(default=1.0, ge=0, le=1)


class InterbasinRequest(BaseModel):
    proposed_transfer_mcm: float = Field(ge=0, le=100)
    godavari_essential_demand_mcm: float = Field(ge=0, le=100, default=5)
    godavari_downstream_requirement_mcm: float = Field(ge=0, le=100, default=10)
    krishna_downstream_requirement_mcm: float = Field(ge=0, le=100, default=4)
    future_storage_reserve_mcm: float = Field(ge=0, le=100, default=32)
    inflow_uncertainty_percent: float = Field(ge=0, le=100, default=25)
    expected_inflow_mcm: float = Field(ge=0, le=1000, default=0)


class DecisionRequest(BaseModel):
    decision: Literal["approved", "rejected", "information_requested"]
    reason: str = Field(min_length=5, max_length=1000)


class SensorInput(BaseModel):
    device_id: str = Field(min_length=1, max_length=80)
    observation_type: str = Field(min_length=1, max_length=80)
    value: float
    unit: str = Field(min_length=1, max_length=40)
    village_id: str | None = None
    observed_at: str | None = None


class AssistantMessage(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    language: Literal["en", "te", "hi", "ta"] = "en"
