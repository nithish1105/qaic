import type { components } from "./schema";

export type Schemas = components["schemas"];
export type AdminLoginRequest = Schemas["AdminLoginRequest"];
export type AdminDemoAccountItem = Schemas["AdminDemoAccountItem"];
export type AdminDemoAccountsResponse = Schemas["AdminDemoAccountsResponse"];
export type AdminDemoLoginRequest = Schemas["AdminDemoLoginRequest"];
export type FarmerOTPRequest = Schemas["FarmerOTPRequest"];
export type FarmerOTPRequestResponse = Schemas["FarmerOTPRequestResponse"];
export type FarmerOTPVerifyRequest = Schemas["FarmerOTPVerifyRequest"];
export type AuthUserSummary = Schemas["AuthUserSummary"];
export type AuthSessionResponse = Schemas["AuthSessionResponse"];
export type SessionItem = Schemas["SessionItem"];
export type SessionListResponse = Schemas["SessionListResponse"];
export type MessageResponse = Schemas["MessageResponse"];
export type ChangePasswordRequest = Schemas["ChangePasswordRequest"];
export type UserListResponse = Schemas["UserListResponse"];
export type RegionListResponse = Schemas["RegionListResponse"];
export type RegionSummary = Schemas["RegionSummary"];
export type WaterRequestItem = Schemas["WaterRequestItem"];
export type WaterRequestListResponse = Schemas["WaterRequestListResponse"];
export type WaterRequestCreate = Schemas["WaterRequestCreate"];
export type WaterRequestFarmerUpdate = Schemas["WaterRequestFarmerUpdate"];
export type WaterRequestWithdrawRequest = Schemas["WaterRequestWithdrawRequest"];
export type SoilReportCorrectionRequest = Schemas["SoilReportCorrectionRequest"];
export type NotificationPreferencesPayload = Schemas["NotificationPreferencesPayload"];
export type NotificationItem = Schemas["NotificationItem"];
export type AllocationRunItem = Schemas["AllocationRunItem"];
export type AllocationRunListResponse = Schemas["AllocationRunListResponse"];
export type AllocationRunCreateRequest = Schemas["AllocationRunCreateRequest"];
export type AllocationApprovalRequest = Schemas["AllocationApprovalRequest"];
export type NotificationListResponse = Schemas["NotificationListResponse"];
export type AuditLogListResponse = Schemas["AuditLogListResponse"];
export type ReservoirItem = Schemas["ReservoirItem"];
export type ReservoirDetailItem = Schemas["ReservoirDetailItem"];
export type CanalDetailItem = Schemas["CanalDetailItem"];
export type CanalItem = CanalDetailItem;
export type NetworkNodeItem = Schemas["NetworkNodeItem"];
export type NetworkEdgeItem = Schemas["NetworkEdgeItem"];
export type NetworkEdgeUpdate = Schemas["NetworkEdgeUpdate"];
export type OutletDetailItem = Schemas["OutletDetailItem"];
export type CommandAreaItem = Schemas["CommandAreaItem"];
export type TransferLinkItem = Schemas["TransferLinkItem"];
export type LegalConstraintItem = Schemas["LegalConstraintItem"];
export type LegalConstraintCreate = Schemas["LegalConstraintCreate"];
export type LegalConstraintUpdate = Schemas["LegalConstraintUpdate"];
export type NetworkGraphResponse = Schemas["NetworkGraphResponse"];
export type NetworkPathsResponse = Schemas["NetworkPathsResponse"];
export type ValidationReportResponse = Schemas["ValidationReportResponse"];
export type HeadTailResponse = Schemas["HeadTailResponse"];
export type VillageSourceSummaryResponse = Schemas["VillageSourceSummaryResponse"];
export type CropReferenceItem = Schemas["CropReferenceItem"];
export type CropReferenceUpdateRequest = Schemas["CropReferenceUpdateRequest"];
export type CropCsvImportResponse = Schemas["CropCsvImportResponse"];
export type DemandPeriodItem = Schemas["DemandPeriodItem"];
export type VillageDemandResponse = Schemas["VillageDemandResponse"];
export type RegionDemandSummaryResponse = Schemas["RegionDemandSummaryResponse"];
export type DemandRecomputeRequest = Schemas["DemandRecomputeRequest"];
export type DemandJobStatusResponse = Schemas["DemandJobStatusResponse"];
export type DataHealthResponse = Schemas["DataHealthResponse"];
export type VillageStressResponse = Schemas["VillageStressResponse"];
export type RegionStressSummaryResponse = Schemas["RegionStressSummaryResponse"];
export type MLModelItem = Schemas["MLModelItem"];
export type MLModelRegistryResponse = Schemas["MLModelRegistryResponse"];
export type HealthResponse = Schemas["HealthResponse"];
export type PreRunValidationResponse = Schemas["PreRunValidationResponse"];
export type OptimizerRunCreateRequest = Schemas["OptimizerRunCreateRequest"];
export type OptimizerApprovalActionRequest = Schemas["OptimizerApprovalActionRequest"];
export type OptimizerRunHeaderItem = Schemas["OptimizerRunHeaderItem"];
export type VillageAllocationRow = Schemas["VillageAllocationRow"];
export type PeriodDeliveryRow = Schemas["PeriodDeliveryRow"];
export type OptimizerResultsResponse = Schemas["OptimizerResultsResponse"];
export type EdgeFlowRow = Schemas["EdgeFlowRow"];
export type SankeyNodeItem = Schemas["SankeyNode"];
export type SankeyLinkItem = Schemas["SankeyLink"];
export type OptimizerFlowsResponse = Schemas["OptimizerFlowsResponse"];
export type OptimizerFairnessResponse = Schemas["OptimizerFairnessResponse"];
export type ReservoirTrajectoryRow = Schemas["ReservoirTrajectoryRow"];
export type ConstraintShadowRow = Schemas["ConstraintShadowRow"];
export type OptimizerConstraintsResponse = Schemas["OptimizerConstraintsResponse"];
export type OptimizerExplanationsResponse = Schemas["OptimizerExplanationsResponse"];
export type OptimizerComparisonResponse = Schemas["OptimizerComparisonResponse"];
export type QuboPreviewRequest = Schemas["QuboPreviewRequest"];
export type QuboPreviewResponse = Schemas["QuboPreviewResponse"];
export type QaoaExperimentRequest = Schemas["QaoaExperimentRequest"];
export type QuantumExperimentItem = Schemas["QuantumExperimentItem"];
export type QuantumHardwareStatusResponse = Schemas["QuantumHardwareStatusResponse"];
export type BenchmarkSuiteRequest = Schemas["BenchmarkSuiteRequest"];
export type BenchmarkSuiteResponse = Schemas["BenchmarkSuiteResponse"];
export type FarmerApprovedAllocationResponse = Schemas["FarmerApprovedAllocationResponse"];
// Prompt 7 Administrator Portal schemas
export type AdminOverviewResponse = Schemas["AdminOverviewResponse"];
export type AttentionItem = Schemas["AttentionItem"];
export type ReservoirGaugeSummary = Schemas["ReservoirGaugeSummary"];
export type ReservoirDetailResponse = Schemas["ReservoirDetailResponse"];
export type ManualReservoirObservationRequest = Schemas["ManualReservoirObservationRequest"];
export type CanalFlowSummaryItem = Schemas["CanalFlowSummaryItem"];
export type SoilReportItem = Schemas["SoilReportItem"];
export type SoilReportVerifyRequest = Schemas["SoilReportVerifyRequest"];
export type BulkRequestReviewPayload = Schemas["BulkRequestReviewPayload"];
export type SystemSettingItem = Schemas["SystemSettingItem"];
export type AlertRuleItem = Schemas["AlertRuleItem"];
export type AlertRuleUpdateRequest = Schemas["AlertRuleUpdateRequest"];
export type AlertEvaluateResponse = Schemas["AlertEvaluateResponse"];
export type ReportTemplateItem = Schemas["ReportTemplateItem"];
export type ScheduledReportItem = Schemas["ScheduledReportItem"];
export type ScheduledReportCreateRequest = Schemas["ScheduledReportCreateRequest"];
export type ImportWizardPreviewRequest = Schemas["ImportWizardPreviewRequest"];
export type ImportWizardJobItem = Schemas["ImportWizardJobItem"];
export type AuditChainVerifyResponse = Schemas["AuditChainVerifyResponse"];
export type CreateUserRequest = Schemas["CreateUserRequest"];
export type CreateUserResponse = Schemas["CreateUserResponse"];
export type UpdateUserRoleRequest = Schemas["UpdateUserRoleRequest"];
export type UpdateUserScopesRequest = Schemas["UpdateUserScopesRequest"];
export type UserStatusUpdateRequest = Schemas["UserStatusUpdateRequest"];
export type TwoFactorResetResponse = Schemas["TwoFactorResetResponse"];
export type DataSourceItem = Schemas["DataSourceItem"];
// Prompt 9 Godavari-Krishna Transfer Scenario schemas
export type TransferWeightsSchema = Schemas["TransferWeightsSchema"];
export type TransferPresetItem = Schemas["TransferPresetItem"];
export type TransferPrecheckResponse = Schemas["TransferPrecheckResponse"];
export type TransferScenarioSetCreateRequest = Schemas["TransferScenarioSetCreateRequest"];
export type TransferScenarioItem = Schemas["TransferScenarioItem"];
export type TransferScenarioSetItem = Schemas["TransferScenarioSetItem"];
export type TransferScenarioSetStatusResponse = Schemas["TransferScenarioSetStatusResponse"];
export type TransferImpactResponse = Schemas["TransferImpactResponse"];
export type TransferMarkRecommendedRequest = Schemas["TransferMarkRecommendedRequest"];
export type TransferPresentToAuthorityRequest = Schemas["TransferPresentToAuthorityRequest"];

export interface TransferWeeklyRow {
  period_index: number;
  label: string;
  transfer_m3: number;
  transfer_mcm: number;
  transfer_tmc: number;
  delivered_mcm: number;
  loss_mcm: number;
  flow_m3s: number;
  flow_cusecs: number;
  energy_mwh: number;
  is_active: boolean;
}

export interface BasinImpactMetrics {
  demand_mcm?: number;
  demand_tmc?: number;
  allocated_mcm?: number;
  deficit_mcm?: number;
  deficit_tmc?: number;
  satisfaction_pct?: number;
  essential_satisfaction_pct?: number;
  tail_satisfaction_pct?: number;
  initial_storage_mcm?: number;
  end_storage_mcm?: number;
  end_storage_tmc?: number;
  min_storage_mcm?: number;
  min_live_storage_pct?: number;
  carry_over_floor_mcm?: number;
  carry_over_margin_mcm?: number;
  end_storage_range_tmc?: [number, number];
  deficit_range_mcm?: [number, number];
  transfer_range_tmc?: [number, number];
  fairness?: {
    gini?: number;
    max_min_ratio?: number;
    theil_index?: number;
  };
}

export interface PairedValueItem {
  metric: string;
  basin: "godavari" | "krishna";
  delta: number;
  unit: string;
  polarity: "gain" | "cost" | "neutral";
  label: string;
}

export interface ValueOfTransferSummary {
  comparable?: boolean;
  krishna_deficit_delta_mcm?: number;
  krishna_satisfaction_delta_pp?: number;
  krishna_tail_satisfaction_delta_pp?: number;
  krishna_gini_delta?: number;
  krishna_end_storage_delta_mcm?: number;
  godavari_deficit_delta_mcm?: number;
  godavari_gini_delta?: number;
  godavari_end_storage_delta_mcm?: number;
  godavari_end_storage_delta_tmc?: number;
  godavari_min_live_pct_delta_pp?: number;
  paired_items?: PairedValueItem[];
}

export interface LegalComplianceCheck {
  code: string;
  title: string;
  constraint_type: string;
  applies_to_type: string;
  applies_to_id: string;
  source_document: string;
  original_unit: string;
  period: string;
  limit_summary: string;
  observed_summary: string;
  status: "pass" | "fail" | string;
}

export interface LegalComplianceReport {
  overall_status: "pass" | "fail" | "constraint_not_defined" | string;
  feasible_allowed: boolean;
  missing_constraints: Array<{ category: string; status: string; message: string }>;
  checks: LegalComplianceCheck[];
}

export interface SensitivityPoint {
  axis: string;
  label: string;
  delta_pct: number;
  feasible: boolean;
  transfer_mcm: number;
  transfer_tmc: number;
  godavari_carry_over_margin_mcm: number;
  godavari_satisfaction_pct: number;
  krishna_deficit_mcm: number;
  krishna_satisfaction_pct: number;
  harmful_to_source: boolean;
  beneficial_for_krishna: boolean;
}

export interface SensitivityTippingPoint {
  axis: string;
  threshold_delta_pct: number;
  title: string;
  description: string;
}

export interface TransferSensitivityReport {
  baseline_transfer_mcm: number;
  godavari_inflow_curve: SensitivityPoint[];
  link_capacity_curve: SensitivityPoint[];
  demand_surge_curve: SensitivityPoint[];
  tipping_points: SensitivityTippingPoint[];
}

export interface RiskMatrixCell {
  godavari_inflow: string;
  krishna_inflow: string;
  prior_weight: number;
  feasible: boolean;
  transfer_tmc: number;
  transfer_mcm: number;
  godavari_end_tmc: number;
  krishna_deficit_mcm: number;
  godavari_sat_pct: number;
  krishna_sat_pct: number;
}

export interface TransferRiskSummary {
  priors?: Record<string, number>;
  matrix_cells?: RiskMatrixCell[];
  feasible_probability?: number;
  expected_transfer_tmc?: number;
  expected_godavari_end_tmc?: number;
  expected_krishna_deficit_mcm?: number;
  transfer_range_tmc?: [number, number];
  worst_case_godavari_end_tmc?: number;
  worst_case_krishna_deficit_mcm?: number;
}

const ENV_API = process.env.NEXT_PUBLIC_API_URL || process.env.NEXT_PUBLIC_API_BASE_URL;
const BASE_ORIGIN = (ENV_API || "http://localhost:8000/api/v1").replace(/\/api\/v1\/?$/, "");

function getApiOrigin(): string {
  if (ENV_API) return BASE_ORIGIN;
  if (typeof window !== "undefined") {
    return `${window.location.protocol}//${window.location.hostname}:8000`;
  }
  return BASE_ORIGIN;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

let inMemoryCsrfToken: string | null = null;
let refreshPromise: Promise<boolean> | null = null;

function readCsrfCookie(): string | null {
  if (typeof document === "undefined") return null;
  const parts = document.cookie.split(";");
  for (const part of parts) {
    const trimmed = part.trim();
    if (trimmed.startsWith("qwater_csrf=")) {
      return decodeURIComponent(trimmed.slice("qwater_csrf=".length));
    }
  }
  return null;
}

function getCsrfToken(): string | null {
  return inMemoryCsrfToken || readCsrfCookie();
}

async function ensureCsrf(): Promise<string | null> {
  const existing = getCsrfToken();
  if (existing) return existing;
  try {
    const res = await fetch(`${getApiOrigin()}/api/v1/auth/csrf`, {
      credentials: "include",
      cache: "no-store",
    });
    if (!res.ok) return null;
    const data = (await res.json()) as { csrf_token?: string };
    if (data.csrf_token) {
      inMemoryCsrfToken = data.csrf_token;
      return data.csrf_token;
    }
  } catch {
    return null;
  }
  return null;
}

async function tryRefreshSession(): Promise<boolean> {
  if (refreshPromise) return refreshPromise;
  refreshPromise = (async () => {
    try {
      const csrf = await ensureCsrf();
      const headers = new Headers();
      if (csrf) headers.set("X-CSRF-Token", csrf);
      const res = await fetch(`${getApiOrigin()}/api/v1/auth/refresh`, {
        method: "POST",
        headers,
        credentials: "include",
        cache: "no-store",
      });
      if (!res.ok) return false;
      const body = (await res.json()) as AuthSessionResponse;
      if (body.csrf_token) inMemoryCsrfToken = body.csrf_token;
      return true;
    } catch {
      return false;
    } finally {
      refreshPromise = null;
    }
  })();
  return refreshPromise;
}

async function request<T>(
  apiPath: string,
  init: RequestInit = {},
  options: { retryOnAuthError?: boolean } = {}
): Promise<T> {
  const method = (init.method || "GET").toUpperCase();
  const headers = new Headers(init.headers);
  const isMutating = method !== "GET" && method !== "HEAD" && method !== "OPTIONS";

  if (!(init.body instanceof FormData) && init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  if (isMutating && !headers.has("X-CSRF-Token")) {
    const csrf = await ensureCsrf();
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }

  const res = await fetch(`${getApiOrigin()}${apiPath}`, {
    ...init,
    method,
    headers,
    credentials: "include",
    cache: "no-store",
  });

  if (
    res.status === 401 &&
    options.retryOnAuthError !== false &&
    !apiPath.includes("/auth/admin/login") &&
    !apiPath.includes("/auth/farmer/otp/") &&
    !apiPath.includes("/auth/refresh")
  ) {
    const refreshed = await tryRefreshSession();
    if (refreshed) {
      return request<T>(apiPath, init, { retryOnAuthError: false });
    }
  }

  if (!res.ok) {
    const errPayload = (await res.json().catch(() => ({}))) as { detail?: string; message?: string };
    throw new ApiError(errPayload.detail || errPayload.message || `Request failed (${res.status})`, res.status);
  }

  return (await res.json()) as T;
}

export type FarmerProfilePatchPayload = {
  preferred_locale?: "en" | "te" | "hi" | "ta";
  village_lgd_code?: number;
  land_parcel_ref?: string;
  land_area_acres?: number;
  farm_profile?: Record<string, unknown>;
  notification_prefs?: Record<string, unknown>;
  accessibility_prefs?: Record<string, unknown>;
  accept_privacy_notice?: boolean;
  complete_onboarding?: boolean;
};

export interface FarmerDashboardBundle {
  needs_onboarding: boolean;
  user: AuthUserSummary;
  village_source: {
    village_lgd_code: number;
    village_name_en: string;
    reach_position: string;
    canal_name: string;
    canal_code: string | null;
    reservoir_name: string;
    reservoir_code: string | null;
    share_fraction: number;
    is_demo: boolean;
  } | null;
  approved_allocation: {
    has_approved_plan: boolean;
    run_id: string | null;
    run_code: string | null;
    season: string;
    weekly_planned_m3: number;
    equivalents: { m3: number; tanker_loads_10k_liters: number; acre_inches: number };
    satisfaction_pct: number;
    status_label: string;
    transfer_notice?: string | null;
    weeks: Array<{ week_index: number; label: string; allocated_m3: number; demand_m3: number; pct: number }>;
    updated_at: string | null;
    is_demo: boolean;
  } | null;
  crop_demand: {
    weekly_need_m3: number;
    equivalents: { m3: number; tanker_loads_10k_liters: number; acre_inches: number };
    uncertainty_low_m3: number;
    uncertainty_high_m3: number;
    current_week_label: string;
    crops_grown: string[];
    quality_flag: string;
    how_calculated: string[];
    is_demo: boolean;
  } | null;
  weather_strip: {
    rainfall_7d_mm: number;
    soil_moisture_index: number | null;
    stress_category: string;
    quality_label: string;
    updated_at: string;
  } | null;
  groundwater_status?: {
    available: boolean;
    direction?: string;
    message: string;
    station_name?: string | null;
    last_reading_date?: string | null;
    series: Array<{ date: string; depth_m: number }>;
    is_demo: boolean;
  } | null;
  soil_moisture_status?: {
    available: boolean;
    state?: string;
    message: string;
    reading_pct?: number;
    station_name?: string | null;
    last_reading_date?: string | null;
    is_demo: boolean;
  } | null;
  quota: {
    seasonal_submitted: number;
    max_requests_per_season: number;
    remaining_requests: number;
    max_extra_volume_mcm: number;
  };
  latest_requests: Array<{
    id: string;
    reference_code: string;
    request_type: string;
    requested_volume_mcm: number | null;
    approved_volume_mcm: number | null;
    allocated_extra_mcm: number | null;
    crop_name: string | null;
    status: string;
    version: number;
    review_notes: string | null;
    info_requested_prompt: string | null;
    outcome_reason: string | null;
    created_at: string;
  }>;
  soil_reports: Array<{
    id: string;
    reference_code: string;
    status: string;
    ocr_status: string;
    ocr_confidence: number | null;
    extracted_fields: Record<string, unknown>;
    created_at: string;
  }>;
  unread_notifications_count: number;
  recommendation_notice: string;
}

export interface SoilUploadResponse {
  saved: boolean;
  quality_gate: {
    passed: boolean;
    issues: string[];
    tips_en: string[];
    tips_localized: Record<string, string[]>;
    blur_score: number;
    glare_pct: number;
  };
  retake_tips: string[];
  assist_note: string;
  soil_report: SoilReportItem | null;
}

export interface FarmerClustersAndFairness {
  clusters: Array<{
    cluster_key: string;
    canal_name: string;
    reach_position: string;
    villages: string[];
    request_ids: string[];
    count: number;
    summary_note: string;
  }>;
  fairness_audit: {
    total_requests_evaluated: number;
    by_reach: Array<{ group: string; total: number; approval_rate: number; mean_evidence_score: number | null }>;
    by_language: Array<{ group: string; total: number; approval_rate: number; mean_evidence_score: number | null }>;
    by_village_size: Array<{ group: string; total: number; approval_rate: number; mean_evidence_score: number | null }>;
    disparity_alerts: string[];
    note: string;
  };
}

// Prompt 10 IoT Sensors, Groundwater Analytics & Multilingual Assistant Types
export type IoTIngestRequest = Schemas["IoTIngestRequest"];
export type IoTIngestResponse = Schemas["IoTIngestResponse"];
export type DeviceRegisterRequest = Schemas["DeviceRegisterRequest"];
export type DeviceRegisterResponse = Schemas["DeviceRegisterResponse"];
export type DeviceCalibrationCreateRequest = Schemas["DeviceCalibrationCreateRequest"];
export type DeviceStatusUpdateRequest = Schemas["DeviceStatusUpdateRequest"];
export type ReadingQCReviewRequest = Schemas["ReadingQCReviewRequest"];
export type AquiferParameterUpdateRequest = Schemas["AquiferParameterUpdateRequest"];
export type GroundwaterThresholdUpdateRequest = Schemas["GroundwaterThresholdUpdateRequest"];
export type AssistantChatRequest = Schemas["AssistantChatRequest"];
export type AssistantChatResponse = Schemas["AssistantChatResponse"];
export type AssistantFeedbackRequest = Schemas["AssistantFeedbackRequest"];
export interface IoTDeviceSummaryItem {
  id: string;
  device_code: string;
  device_type_code: string;
  name: string;
  status: string;
  firmware_version: string;
  district_lgd_code?: number | null;
  village_lgd_code?: number | null;
  station_code?: string | null;
  site_name?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  elevation_masl?: number | null;
  battery_pct?: number | null;
  signal_dbm?: number | null;
  uptime_pct: number;
  last_seen_at?: string | null;
  latest_value?: number | null;
  latest_unit?: string | null;
  latest_quality?: string | null;
  is_demo: boolean;
}

export interface IoTDeviceListResponse {
  total: number;
  health_summary: Record<string, number>;
  devices: IoTDeviceSummaryItem[];
  geojson: {
    type: "FeatureCollection";
    features: Array<{
      type: "Feature";
      geometry: { type: "Point"; coordinates: [number, number] };
      properties: {
        id: string;
        device_code: string;
        device_type_code: string;
        name: string;
        status: string;
        latest_value: number | null;
        latest_unit: string | null;
        latest_quality: string;
        is_demo: boolean;
      };
    }>;
  };
}

export interface IoTDeviceDetailResponse {
  device: {
    id: string;
    device_code: string;
    device_type_code: string;
    name: string;
    hardware_class_note: string;
    firmware_version: string;
    schema_version: string;
    status: string;
    allowed_topics: string[];
    battery_pct: number | null;
    signal_dbm: number | null;
    uptime_pct: number;
    last_seen_at: string | null;
    is_demo: boolean;
  };
  installation: {
    station_code: string;
    site_name: string;
    district_lgd_code: number;
    village_lgd_code: number | null;
    latitude: number;
    longitude: number;
    elevation_masl: number;
    measuring_point_height_m: number;
    sensor_depth_m: number | null;
    aquifer_type: string | null;
  } | null;
  calibrations: Array<{
    id: string;
    metric_type: string;
    slope: number;
    offset: number;
    source_reference: string;
    notes: string | null;
    calibrated_at: string;
    is_active: boolean;
  }>;
  maintenance_logs: Array<{
    id: string;
    action_type: string;
    summary: string;
    notes: string | null;
    logged_at: string;
  }>;
  recent_readings: Array<{
    id: string;
    metric_type: string;
    raw_value: number | null;
    corrected_value: number | null;
    metric_value: number;
    unit: string;
    quality: string;
    quality_reason: string | null;
    review_status: string;
    is_backfill: boolean;
    observed_at: string;
    is_demo: boolean;
  }>;
}

export interface IoTQcReadingItem {
  id: string;
  sensor_id: string;
  metric_type: string;
  raw_value: number | null;
  corrected_value: number | null;
  metric_value: number;
  unit: string;
  quality: string;
  quality_reason: string | null;
  review_status: string;
  review_notes: string | null;
  observed_at: string;
  is_demo: boolean;
}

export interface IoTDeadLetterItem {
  id: string;
  device_code: string | null;
  topic: string | null;
  error_code: string;
  error_detail: string;
  received_at: string;
}

export interface GroundwaterStationSummary {
  station_code: string;
  site_name: string;
  district_lgd_code: number;
  village_lgd_code: number | null;
  latitude: number;
  longitude: number;
  device_status: string;
  latest_depth_m: number | null;
  latest_head_masl: number | null;
  sen_slope_m_yr: number;
  mk_p_value: number;
  direction: string;
  statistically_significant: boolean;
  stress_category: string;
  is_demo: boolean;
}

export interface GroundwaterTrendsResponse {
  district_lgd: number | null;
  stations: GroundwaterStationSummary[];
  signal_separation: {
    status: string;
    rainfall_response_r: number | null;
    canal_seepage_r: number | null;
    pumping_meter_coverage: string;
    note: string;
  };
  is_demo: boolean;
}

export interface GroundwaterStationSeriesResponse {
  station_code: string;
  site_name: string;
  district_lgd_code: number | null;
  village_lgd_code: number | null;
  latitude: number | null;
  longitude: number | null;
  elevation_masl: number | null;
  measuring_point_height_m: number | null;
  sensor_depth_m: number | null;
  aquifer_type: string | null;
  device_status: string;
  is_demo: boolean;
  latest_depth_m: number | null;
  latest_head_masl: number | null;
  pre_monsoon_depth_m: number | null;
  post_monsoon_depth_m: number | null;
  pre_to_post_rise_m: number | null;
  stress: { category: string; rationale: string };
  trend: {
    n_points: number;
    ols_depth_slope_m_yr: number;
    ols_p_value: number;
    sen_depth_slope_m_yr: number;
    mk_s: number;
    mk_z: number;
    mk_p_value: number;
    statistically_significant: boolean;
    direction: string;
  };
  seasonal_pattern: Array<{ month: number; mean_depth_m: number; samples: number }>;
  nearby_wells: Array<{
    station_code: string;
    site_name: string;
    distance_km: number;
    latest_depth_m: number | null;
    device_status: string;
  }>;
  series: Array<{
    date: string;
    depth_to_water_m: number;
    water_level_masl: number;
    quality: string;
    quality_reason: string | null;
  }>;
}

export interface LevelChangeSurfaceResponse {
  method: string;
  station_count: number;
  station_density_per_100km2: number;
  reliability_status: string;
  reliability_warning: string;
  loocv_rmse_m: number | null;
  grid_points: Array<{ lon: number; lat: number; predicted_change_m: number; std_error_m: number }>;
  mandal_summaries: Array<{ mandal_lgd_code: number; mandal_name: string; mean_change_m: number; uncertainty_m: number }>;
  stations_used: Array<{
    station_code: string;
    site_name: string;
    mandal_lgd_code: number | null;
    lon: number;
    lat: number;
    change_m: number;
    latest_depth_m: number;
  }>;
  is_demo: boolean;
}

export interface RechargeEstimateResponse {
  status: "parameters_missing" | "estimated_rough";
  district_lgd: number;
  missing_parameters?: string[];
  method: string;
  specific_yield?: number;
  specific_yield_confidence?: string;
  aquifer_area_ha?: number;
  area_confidence?: string;
  source_reference?: string;
  stations_sampled?: number;
  recharge_mcm: number | null;
  recharge_range_mcm: [number, number] | null;
  wtf_details?: Record<string, number>;
  soil_water_balance?: {
    method: string;
    estimated_recharge_mcm: number;
    rain_mm_proxy: number;
    etc_mm_proxy: number;
    quality: string;
  } | null;
  canal_seepage?: {
    method: string;
    canal_delivery_mcm: number;
    mean_loss_fraction: number;
    estimated_seepage_recharge_mcm: number;
    quality: string;
  } | null;
  statement: string;
  assumptions: string[];
  is_demo: boolean;
}

export interface AllocationFeedbackLoopResponse {
  district_lgd: number;
  wsi_integration_version: string;
  note: string;
  command_areas: Array<{
    command_area_id: string;
    command_area_name: string;
    canal_delivery_mcm: number | null;
    canal_delivery_tag: string;
    estimated_seepage_mcm: number | null;
    seepage_tag: string;
    groundwater_response_m: number | null;
    groundwater_tag: string;
    estimated_recharge_mcm: number | null;
    recharge_tag: string;
    wsi_note: string;
  }>;
}

export interface AquiferParameterItem {
  id: string;
  district_lgd_code: number;
  mandal_lgd_code: number | null;
  aquifer_unit: string;
  specific_yield: number | null;
  specific_yield_uncertainty: number;
  specific_yield_confidence: string;
  aquifer_area_ha: number | null;
  area_uncertainty_pct: number;
  area_confidence: string;
  recession_rate_m_day: number;
  canal_seepage_recharge_fraction: number;
  source_reference: string;
  quality: string;
  is_demo: boolean;
  updated_at: string;
}

export interface GroundwaterStressThresholdItem {
  category: string;
  min_depth_m: number;
  max_depth_m: number | null;
  min_decline_m_year: number;
  source_note: string;
  updated_at: string;
}

export interface AssistantAnalyticsResponse {
  total_turns: number;
  status_badge: string;
  languages_used: Record<string, number>;
  top_topics: Array<{ topic: string; count: number }>;
  unanswered_topics: Array<{ topic: string; count: number }>;
  fallback_rate_pct: number;
  grounding_pass_rate_pct: number;
  median_latency_ms: number;
  feedback_summary: Record<string, number>;
  recent_feedback_anonymous: Array<{
    role_mode: string;
    locale: string;
    intent: string;
    rating: string;
    comment: string | null;
    created_at: string;
  }>;
}

export interface AssistantToolDoc {
  name: string;
  mode: string;
  read_only: boolean;
  description: string;
}

export const apiClient = {
  health: () => request<HealthResponse>("/api/v1/health"),

  adminLogin: async (payload: AdminLoginRequest): Promise<AuthSessionResponse> => {
    const data = await request<AuthSessionResponse>("/api/v1/auth/admin/login", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    inMemoryCsrfToken = data.csrf_token;
    return data;
  },

  listDemoAdminAccounts: () => request<AdminDemoAccountsResponse>("/api/v1/auth/admin/demo-accounts"),

  adminDemoLogin: async (payload: AdminDemoLoginRequest): Promise<AuthSessionResponse> => {
    const data = await request<AuthSessionResponse>("/api/v1/auth/admin/demo-login", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    inMemoryCsrfToken = data.csrf_token;
    return data;
  },

  requestFarmerOtp: (payload: FarmerOTPRequest) =>
    request<FarmerOTPRequestResponse>("/api/v1/auth/farmer/otp/request", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  verifyFarmerOtp: async (payload: FarmerOTPVerifyRequest): Promise<AuthSessionResponse> => {
    const data = await request<AuthSessionResponse>("/api/v1/auth/farmer/otp/verify", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    inMemoryCsrfToken = data.csrf_token;
    return data;
  },

  getMe: () => request<AuthUserSummary>("/api/v1/auth/me"),

  logout: async (): Promise<MessageResponse> => {
    try {
      return await request<MessageResponse>("/api/v1/auth/logout", { method: "POST" });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        return { status: "ok", detail: "Session already expired." };
      }
      throw err;
    } finally {
      inMemoryCsrfToken = null;
    }
  },

  logoutEverywhere: async (): Promise<MessageResponse> => {
    try {
      return await request<MessageResponse>("/api/v1/auth/logout-everywhere", {
        method: "POST",
      });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        return { status: "ok", detail: "Session already expired." };
      }
      throw err;
    } finally {
      inMemoryCsrfToken = null;
    }
  },

  listSessions: () => request<SessionListResponse>("/api/v1/auth/sessions"),

  revokeSession: (sessionId: string) =>
    request<MessageResponse>(`/api/v1/auth/sessions/${encodeURIComponent(sessionId)}`, {
      method: "DELETE",
    }),

  changePassword: (payload: ChangePasswordRequest) =>
    request<MessageResponse>("/api/v1/auth/password/change", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listPublicVillages: (params?: { district_lgd?: number; q?: string; limit?: number }) => {
    const sp = new URLSearchParams();
    if (params?.district_lgd !== undefined) sp.set("district_lgd", String(params.district_lgd));
    if (params?.q) sp.set("q", params.q);
    if (params?.limit) sp.set("limit", String(params.limit));
    const qs = sp.toString();
    return request<RegionListResponse>(`/api/v1/regions/public/villages${qs ? `?${qs}` : ""}`);
  },

  listDistricts: () => request<RegionListResponse>("/api/v1/regions/districts"),

  listUsers: (params?: { role?: string; verification_status?: string }) => {
    const sp = new URLSearchParams();
    if (params?.role) sp.set("role", params.role);
    if (params?.verification_status) sp.set("verification_status", params.verification_status);
    const qs = sp.toString();
    return request<UserListResponse>(`/api/v1/users${qs ? `?${qs}` : ""}`);
  },

  verifyFarmer: (userId: string, decision: "verified" | "rejected", notes?: string) =>
    request<AuthUserSummary>(`/api/v1/users/${encodeURIComponent(userId)}/verify-farmer`, {
      method: "POST",
      body: JSON.stringify({ decision, notes }),
    }),

  listReservoirs: () => request<ReservoirDetailItem[]>("/api/v1/network/reservoirs"),
  listCanals: () => request<CanalDetailItem[]>("/api/v1/network/canals"),
  listCommandAreas: (districtLgd?: number) => {
    const qs = districtLgd !== undefined ? `?district_lgd=${districtLgd}` : "";
    return request<CommandAreaItem[]>(`/api/v1/network/command-areas${qs}`);
  },
  listOutlets: (canalId?: string) => {
    const qs = canalId ? `?canal_id=${encodeURIComponent(canalId)}` : "";
    return request<OutletDetailItem[]>(`/api/v1/network/outlets${qs}`);
  },
  getNetworkGraph: (params?: {
    district_lgd?: number;
    basin_id?: string;
    command_area_id?: string;
  }) => {
    const sp = new URLSearchParams();
    if (params?.district_lgd !== undefined) sp.set("district_lgd", String(params.district_lgd));
    if (params?.basin_id) sp.set("basin_id", params.basin_id);
    if (params?.command_area_id) sp.set("command_area_id", params.command_area_id);
    const qs = sp.toString();
    return request<NetworkGraphResponse>(`/api/v1/network/graph${qs ? `?${qs}` : ""}`);
  },
  getNetworkPaths: (from: string, to: string) =>
    request<NetworkPathsResponse>(
      `/api/v1/network/paths?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`
    ),
  getNetworkValidation: (districtLgd?: number) => {
    const qs = districtLgd !== undefined ? `?district_lgd=${districtLgd}` : "";
    return request<ValidationReportResponse>(`/api/v1/network/validation${qs}`);
  },
  getHeadTailClassification: (districtLgd?: number) => {
    const qs = districtLgd !== undefined ? `?district_lgd=${districtLgd}` : "";
    return request<HeadTailResponse>(`/api/v1/network/head-tail-classification${qs}`);
  },
  getVillageSources: (lgdCode: number) =>
    request<VillageSourceSummaryResponse>(`/api/v1/network/villages/${lgdCode}/sources`),
  updateNetworkEdge: (edgeId: string, payload: NetworkEdgeUpdate) =>
    request<NetworkEdgeItem>(`/api/v1/network/edges/${encodeURIComponent(edgeId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  listConstraints: () => request<LegalConstraintItem[]>("/api/v1/network/constraints"),
  createConstraint: (payload: LegalConstraintCreate) =>
    request<LegalConstraintItem>("/api/v1/network/constraints", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateConstraint: (constraintId: string, payload: LegalConstraintUpdate) =>
    request<LegalConstraintItem>(`/api/v1/network/constraints/${encodeURIComponent(constraintId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteConstraint: (constraintId: string) =>
    request<Record<string, string>>(`/api/v1/network/constraints/${encodeURIComponent(constraintId)}`, {
      method: "DELETE",
    }),

  listCrops: () => request<CropReferenceItem[]>("/api/v1/demand/crops"),
  updateCrop: (cropCode: string, payload: CropReferenceUpdateRequest) =>
    request<CropReferenceItem>(`/api/v1/demand/crops/${encodeURIComponent(cropCode)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  importCropsCsv: (csvText: string, isDemo = false) =>
    request<CropCsvImportResponse>("/api/v1/demand/crops/import-csv", {
      method: "POST",
      body: JSON.stringify({ csv_text: csvText, is_demo: isDemo }),
    }),
  getVillageDemand: (
    lgdCode: number,
    params?: { season?: string; scenario?: string; period_type?: string; year?: number }
  ) => {
    const sp = new URLSearchParams();
    if (params?.season) sp.set("season", params.season);
    if (params?.scenario) sp.set("scenario", params.scenario);
    if (params?.period_type) sp.set("period_type", params.period_type);
    if (params?.year) sp.set("year", String(params.year));
    const qs = sp.toString();
    return request<VillageDemandResponse>(
      `/api/v1/demand/villages/${lgdCode}${qs ? `?${qs}` : ""}`
    );
  },
  getRegionDemandSummary: (
    lgdCode: number,
    params?: { season?: string; scenario?: string; group_by?: string; year?: number }
  ) => {
    const sp = new URLSearchParams();
    if (params?.season) sp.set("season", params.season);
    if (params?.scenario) sp.set("scenario", params.scenario);
    if (params?.group_by) sp.set("group_by", params.group_by);
    if (params?.year) sp.set("year", String(params.year));
    const qs = sp.toString();
    return request<RegionDemandSummaryResponse>(
      `/api/v1/demand/regions/${lgdCode}/summary${qs ? `?${qs}` : ""}`
    );
  },
  triggerDemandRecompute: (payload: DemandRecomputeRequest) =>
    request<DemandJobStatusResponse>("/api/v1/demand/recompute", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getDemandJobStatus: (jobId: string) =>
    request<DemandJobStatusResponse>(`/api/v1/demand/recompute/${encodeURIComponent(jobId)}`),
  getDataHealth: () => request<DataHealthResponse>("/api/v1/demand/data-health"),
  getVillageStress: (lgdCode: number, season = "kharif", year = 2025) =>
    request<VillageStressResponse>(
      `/api/v1/stress/villages/${lgdCode}?season=${encodeURIComponent(season)}&year=${year}`
    ),
  getRegionStressSummary: (lgdCode: number, season = "kharif", year = 2025) =>
    request<RegionStressSummaryResponse>(
      `/api/v1/stress/regions/${lgdCode}/summary?season=${encodeURIComponent(season)}&year=${year}`
    ),
  listMlModels: () => request<MLModelRegistryResponse>("/api/v1/models"),
  trainMlModels: (season = "kharif", year = 2025) =>
    request<MLModelItem[]>(
      `/api/v1/models/train?season=${encodeURIComponent(season)}&year=${year}`,
      { method: "POST" }
    ),
  activateMlModel: (modelId: string) =>
    request<MLModelItem>(`/api/v1/models/${encodeURIComponent(modelId)}/activate`, {
      method: "POST",
    }),

  listRequests: () => request<WaterRequestListResponse>("/api/v1/requests"),
  createRequest: (payload: WaterRequestCreate, idempotencyKey?: string) =>
    request<WaterRequestItem>("/api/v1/requests", {
      method: "POST",
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
      body: JSON.stringify(payload),
    }),

  reviewRequest: (
    requestId: string,
    decision: "under_review" | "needs_more_info" | "approved" | "partially_approved" | "rejected" | "fulfilled",
    reviewNotes: string,
    approvedVolumeMcm?: number | null
  ) =>
    request<WaterRequestItem>(`/api/v1/requests/${encodeURIComponent(requestId)}/review`, {
      method: "POST",
      body: JSON.stringify({
        decision,
        review_notes: reviewNotes,
        approved_volume_mcm: approvedVolumeMcm ?? undefined,
      }),
    }),
  updateFarmerRequest: (requestId: string, payload: WaterRequestFarmerUpdate) =>
    request<WaterRequestItem>(`/api/v1/requests/${encodeURIComponent(requestId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  withdrawFarmerRequest: (requestId: string, reason: string) =>
    request<WaterRequestItem>(`/api/v1/requests/${encodeURIComponent(requestId)}/withdraw`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  uploadRequestAttachment: async (requestId: string, file: File): Promise<Schemas["AttachmentItem"]> => {
    const fd = new FormData();
    fd.append("file", file);
    return request<Schemas["AttachmentItem"]>(
      `/api/v1/requests/${encodeURIComponent(requestId)}/attachments`,
      { method: "POST", body: fd }
    );
  },
  requestAttachmentFileUrl: (attachmentId: string) =>
    `${getApiOrigin()}/api/v1/requests/attachments/${encodeURIComponent(attachmentId)}/file`,
  checkRequestEvidence: (requestId: string) =>
    request<WaterRequestItem>(`/api/v1/requests/${encodeURIComponent(requestId)}/check-evidence`, {
      method: "POST",
    }),
  getAdminClustersAndFairness: () =>
    request<FarmerClustersAndFairness>("/api/v1/requests/admin/clusters-and-fairness"),

  listAllocationRuns: () => request<AllocationRunListResponse>("/api/v1/allocations/runs"),
  createAllocationRun: (payload: AllocationRunCreateRequest) =>
    request<AllocationRunItem>("/api/v1/allocations/runs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  approveAllocationRun: (runId: string, payload: AllocationApprovalRequest) =>
    request<AllocationRunItem>(`/api/v1/allocations/runs/${encodeURIComponent(runId)}/approval`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listNotifications: () => request<NotificationListResponse>("/api/v1/notifications"),
  markNotificationRead: (id: string) =>
    request<Schemas["NotificationItem"]>(`/api/v1/notifications/${encodeURIComponent(id)}/read`, {
      method: "POST",
    }),
  markAllNotificationsRead: () =>
    request<MessageResponse>("/api/v1/notifications/mark-all-read", { method: "POST" }),
  getNotificationPrefs: () =>
    request<NotificationPreferencesPayload>("/api/v1/notifications/preferences"),
  updateNotificationPrefs: (payload: NotificationPreferencesPayload) =>
    request<NotificationPreferencesPayload>("/api/v1/notifications/preferences", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  getNotificationDeliveryStats: () =>
    request<{ total_dispatched: number; by_channel: Record<string, Record<string, number>> }>(
      "/api/v1/notifications/delivery-stats"
    ),
  retryFailedNotifications: () =>
    request<{ status: string; retried_count: number }>("/api/v1/notifications/retry-failed", {
      method: "POST",
    }),

  getFarmerDashboard: (villageLgd?: number) =>
    request<FarmerDashboardBundle>(
      `/api/v1/farmer/dashboard${villageLgd !== undefined ? `?village_lgd_code=${villageLgd}` : ""}`
    ),
  updateFarmerProfile: (payload: FarmerProfilePatchPayload) =>
    request<AuthUserSummary>("/api/v1/farmer/me/profile", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  exportFarmerData: () => request<Record<string, unknown>>("/api/v1/farmer/me/export"),
  requestFarmerDeletion: (reason: string) =>
    request<{ status: string; requested_at: string; detail: string }>("/api/v1/farmer/me/deletion-request", {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),

  listAuditLogs: (
    params?:
      | number
      | {
          limit?: number;
          page?: number;
          page_size?: number;
          action?: string;
          outcome?: string;
          actor_role?: string;
          q?: string;
        }
  ) => {
    if (typeof params === "number") {
      return request<AuditLogListResponse>(`/api/v1/audit/logs?limit=${params}`);
    }
    const sp = new URLSearchParams();
    if (params?.limit !== undefined) sp.set("limit", String(params.limit));
    if (params?.page !== undefined) sp.set("page", String(params.page));
    if (params?.page_size !== undefined) sp.set("page_size", String(params.page_size));
    if (params?.action) sp.set("action", params.action);
    if (params?.outcome) sp.set("outcome", params.outcome);
    if (params?.actor_role) sp.set("actor_role", params.actor_role);
    if (params?.q) sp.set("q", params.q);
    const qs = sp.toString();
    return request<AuditLogListResponse>(`/api/v1/audit/logs${qs ? `?${qs}` : ""}`);
  },
  verifyAuditChain: () => request<AuditChainVerifyResponse>("/api/v1/audit/verify-chain"),
  auditExportUrl: (format: "csv" | "json" = "csv", limit = 500) =>
    `${getApiOrigin()}/api/v1/audit/export?format=${format}&limit=${limit}`,

  // Prompt 6 Optimizer, Quantum Simulator & Benchmarks
  precheckOptimizer: (districtLgd = 510, season = "kharif", year = 2025) =>
    request<PreRunValidationResponse>(
      `/api/v1/optimizer/precheck?district_lgd=${districtLgd}&season=${encodeURIComponent(season)}&year=${year}`
    ),
  createOptimizerRun: (payload: OptimizerRunCreateRequest) =>
    request<OptimizerRunHeaderItem>("/api/v1/optimizer/runs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listOptimizerRuns: (districtLgd?: number, statusFilter?: string) => {
    const sp = new URLSearchParams();
    if (districtLgd !== undefined) sp.set("district_lgd", String(districtLgd));
    if (statusFilter) sp.set("status", statusFilter);
    const qs = sp.toString();
    return request<OptimizerRunHeaderItem[]>(`/api/v1/optimizer/runs${qs ? `?${qs}` : ""}`);
  },
  getOptimizerRun: (runId: string) =>
    request<OptimizerRunHeaderItem>(`/api/v1/optimizer/runs/${encodeURIComponent(runId)}`),
  cancelOptimizerRun: (runId: string) =>
    request<OptimizerRunHeaderItem>(`/api/v1/optimizer/runs/${encodeURIComponent(runId)}/cancel`, {
      method: "POST",
    }),
  getOptimizerResults: (runId: string) =>
    request<OptimizerResultsResponse>(`/api/v1/optimizer/runs/${encodeURIComponent(runId)}/results`),
  getOptimizerFlows: (runId: string, periodIndex = 1) =>
    request<OptimizerFlowsResponse>(
      `/api/v1/optimizer/runs/${encodeURIComponent(runId)}/flows?period_index=${periodIndex}`
    ),
  getOptimizerFairness: (runId: string) =>
    request<OptimizerFairnessResponse>(`/api/v1/optimizer/runs/${encodeURIComponent(runId)}/fairness`),
  getOptimizerExplanations: (runId: string) =>
    request<OptimizerExplanationsResponse>(
      `/api/v1/optimizer/runs/${encodeURIComponent(runId)}/explanations`
    ),
  getOptimizerConstraints: (runId: string) =>
    request<OptimizerConstraintsResponse>(
      `/api/v1/optimizer/runs/${encodeURIComponent(runId)}/constraints-binding`
    ),
  approveOptimizerRun: (runId: string, payload: OptimizerApprovalActionRequest) =>
    request<OptimizerRunHeaderItem>(`/api/v1/optimizer/runs/${encodeURIComponent(runId)}/approve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  rejectOptimizerRun: (runId: string, payload: OptimizerApprovalActionRequest) =>
    request<OptimizerRunHeaderItem>(`/api/v1/optimizer/runs/${encodeURIComponent(runId)}/reject`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  compareOptimizerRuns: (runIds: string[]) => {
    const sp = new URLSearchParams();
    runIds.forEach((id) => sp.append("run_ids", id));
    return request<OptimizerComparisonResponse>(`/api/v1/optimizer/compare?${sp.toString()}`);
  },
  previewQubo: (payload: QuboPreviewRequest) =>
    request<QuboPreviewResponse>("/api/v1/optimizer/qubo/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  runQaoaExperiment: (payload: QaoaExperimentRequest) =>
    request<QuantumExperimentItem>("/api/v1/optimizer/qubo/run", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getQuantumHardwareStatus: () =>
    request<QuantumHardwareStatusResponse>("/api/v1/optimizer/qubo/hardware-status"),
  refreshQuantumExperimentQpu: (experimentId: string) =>
    request<QuantumExperimentItem>(
      `/api/v1/optimizer/qubo/experiments/${encodeURIComponent(experimentId)}/refresh-qpu`,
      { method: "POST" }
    ),
  listQuantumExperiments: () =>
    request<QuantumExperimentItem[]>("/api/v1/optimizer/qubo/experiments"),
  runBenchmarks: (payload: BenchmarkSuiteRequest) =>
    request<BenchmarkSuiteResponse>("/api/v1/optimizer/benchmarks", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listBenchmarks: (suiteId?: string) =>
    request<{ rows: Array<Record<string, unknown>> }>(
      `/api/v1/optimizer/benchmarks${suiteId ? `?suite_id=${encodeURIComponent(suiteId)}` : ""}`
    ),
  benchmarkCsvUrl: (suiteId?: string) =>
    `${getApiOrigin()}/api/v1/optimizer/benchmarks?format=csv${suiteId ? `&suite_id=${encodeURIComponent(suiteId)}` : ""}`,
  getFarmerMyAllocation: (villageLgdCode?: number) =>
    request<FarmerApprovedAllocationResponse>(
      `/api/v1/optimizer/farmer/my-allocation${villageLgdCode ? `?village_lgd_code=${villageLgdCode}` : ""}`
    ),

  // Prompt 7 Administrator Portal endpoints
  getAdminOverview: (districtLgd?: number) =>
    request<AdminOverviewResponse>(
      `/api/v1/admin/overview${districtLgd !== undefined ? `?district_lgd=${districtLgd}` : ""}`
    ),
  eventsStreamUrl: () => `${getApiOrigin()}/api/v1/admin/events/stream`,

  listSystemSettings: () => request<SystemSettingItem[]>("/api/v1/admin/settings"),
  updateSystemSetting: (key: string, value: Record<string, unknown>) =>
    request<SystemSettingItem>(`/api/v1/admin/settings/${encodeURIComponent(key)}`, {
      method: "PUT",
      body: JSON.stringify({ value }),
    }),
  listAlertRules: () => request<AlertRuleItem[]>("/api/v1/admin/alert-rules"),
  updateAlertRule: (ruleId: string, payload: AlertRuleUpdateRequest) =>
    request<AlertRuleItem>(`/api/v1/admin/alert-rules/${encodeURIComponent(ruleId)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  evaluateAlertRules: () =>
    request<AlertEvaluateResponse>("/api/v1/admin/alert-rules/evaluate", {
      method: "POST",
    }),
  listFailedJobs: () =>
    request<{
      failed_optimizer_runs: Array<{ id: string; run_code: string; title: string; error_message?: string | null; created_at: string }>;
      failed_demand_jobs: Array<{ id: string; job_type: string; season: string; error_message?: string | null; created_at: string }>;
      iot_dead_letters: Array<{ id: string; device_code: string; reason: string; received_at: string }>;
    }>("/api/v1/admin/jobs/failed"),

  listReservoirGauges: (districtLgd?: number) =>
    request<ReservoirGaugeSummary[]>(
      `/api/v1/water/reservoirs${districtLgd !== undefined ? `?district_lgd=${districtLgd}` : ""}`
    ),
  getReservoirDetail: (reservoirId: string) =>
    request<ReservoirDetailResponse>(`/api/v1/water/reservoirs/${encodeURIComponent(reservoirId)}`),
  createManualReservoirObservation: (reservoirId: string, payload: ManualReservoirObservationRequest) =>
    request<{ id: string; reservoir_code: string; quality: string; observed_at: string }>(
      `/api/v1/water/reservoirs/${encodeURIComponent(reservoirId)}/manual-observation`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  listCanalFlowSummary: () => request<CanalFlowSummaryItem[]>("/api/v1/water/canals/flow-summary"),

  withdrawOptimizerRun: (runId: string, payload: OptimizerApprovalActionRequest) =>
    request<OptimizerRunHeaderItem>(`/api/v1/optimizer/runs/${encodeURIComponent(runId)}/withdraw`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getOptimizerRunApprovals: (runId: string) =>
    request<{
      run_id: string;
      run_code: string;
      status: string;
      requires_two_person_approval: boolean;
      approval_count: number;
      items: Array<Record<string, unknown>>;
    }>(`/api/v1/optimizer/runs/${encodeURIComponent(runId)}/approvals`),
  optimizerPlanPdfUrl: (runId: string) =>
    `${getApiOrigin()}/api/v1/optimizer/runs/${encodeURIComponent(runId)}/pdf`,

  listRequestsFiltered: (params?: {
    status?: string;
    request_type?: string;
    district_lgd?: number;
    village_lgd?: number;
    q?: string;
    page?: number;
    page_size?: number;
  }) => {
    const sp = new URLSearchParams();
    if (params?.status) sp.set("status", params.status);
    if (params?.request_type) sp.set("request_type", params.request_type);
    if (params?.district_lgd !== undefined) sp.set("district_lgd", String(params.district_lgd));
    if (params?.village_lgd !== undefined) sp.set("village_lgd", String(params.village_lgd));
    if (params?.q) sp.set("q", params.q);
    if (params?.page !== undefined) sp.set("page", String(params.page));
    if (params?.page_size !== undefined) sp.set("page_size", String(params.page_size));
    const qs = sp.toString();
    return request<WaterRequestListResponse>(`/api/v1/requests${qs ? `?${qs}` : ""}`);
  },
  bulkReviewRequests: (payload: BulkRequestReviewPayload) =>
    request<WaterRequestListResponse>("/api/v1/requests/bulk-review", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listSoilReports: (params?: { status?: string; district_lgd?: number }) => {
    const sp = new URLSearchParams();
    if (params?.status) sp.set("status", params.status);
    if (params?.district_lgd !== undefined) sp.set("district_lgd", String(params.district_lgd));
    const qs = sp.toString();
    return request<SoilReportItem[]>(`/api/v1/soil-reports${qs ? `?${qs}` : ""}`);
  },
  verifySoilReport: (reportId: string, payload: SoilReportVerifyRequest) =>
    request<SoilReportItem>(`/api/v1/soil-reports/${encodeURIComponent(reportId)}/verify`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listMySoilReports: () => request<SoilReportItem[]>("/api/v1/soil-reports/mine"),
  uploadSoilReport: async (
    file: File,
    opts?: {
      village_lgd_code?: number;
      allow_low_quality?: boolean;
      manual_ph?: number;
      manual_ec_ds_m?: number;
      manual_soil_texture?: string;
    }
  ): Promise<SoilUploadResponse> => {
    const fd = new FormData();
    fd.append("file", file);
    if (opts?.village_lgd_code !== undefined) fd.append("village_lgd_code", String(opts.village_lgd_code));
    if (opts?.allow_low_quality) fd.append("allow_low_quality", "true");
    if (opts?.manual_ph !== undefined) fd.append("manual_ph", String(opts.manual_ph));
    if (opts?.manual_ec_ds_m !== undefined) fd.append("manual_ec_ds_m", String(opts.manual_ec_ds_m));
    if (opts?.manual_soil_texture) fd.append("manual_soil_texture", opts.manual_soil_texture);
    return request<SoilUploadResponse>("/api/v1/soil-reports/upload", { method: "POST", body: fd });
  },
  submitFarmerSoilCorrection: (reportId: string, payload: SoilReportCorrectionRequest) =>
    request<SoilReportItem>(`/api/v1/soil-reports/${encodeURIComponent(reportId)}/farmer-correction`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  soilReportFileUrl: (reportId: string) =>
    `${getApiOrigin()}/api/v1/soil-reports/${encodeURIComponent(reportId)}/file`,
  getOcrBenchmark: () => request<Record<string, unknown>>("/api/v1/soil-reports/ocr-benchmark"),

  listReportTemplates: () => request<ReportTemplateItem[]>("/api/v1/reports/templates"),
  reportDownloadUrl: (params: {
    template_id: string;
    format: "pdf" | "xlsx" | "csv";
    district_lgd?: number;
    season?: string;
    scenario?: string;
  }) => {
    const sp = new URLSearchParams();
    sp.set("template_id", params.template_id);
    sp.set("format", params.format);
    if (params.district_lgd !== undefined) sp.set("district_lgd", String(params.district_lgd));
    if (params.season) sp.set("season", params.season);
    if (params.scenario) sp.set("scenario", params.scenario);
    return `${getApiOrigin()}/api/v1/reports/generate?${sp.toString()}`;
  },
  listScheduledReports: () => request<ScheduledReportItem[]>("/api/v1/reports/schedules"),
  createScheduledReport: (payload: ScheduledReportCreateRequest) =>
    request<ScheduledReportItem>("/api/v1/reports/schedules", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  triggerScheduledReport: (scheduleId: string) =>
    request<Record<string, unknown>>(
      `/api/v1/reports/schedules/${encodeURIComponent(scheduleId)}/trigger`,
      { method: "POST" }
    ),

  listImportSources: () =>
    request<{ sources: Array<Record<string, unknown>>; ingestion_runs: Array<Record<string, unknown>> }>(
      "/api/v1/imports/sources"
    ),
  listImportWizardJobs: () => request<ImportWizardJobItem[]>("/api/v1/imports/jobs"),
  previewImportWizard: (payload: ImportWizardPreviewRequest) =>
    request<ImportWizardJobItem>("/api/v1/imports/wizard/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  commitImportWizard: (jobId: string) =>
    request<ImportWizardJobItem>(`/api/v1/imports/wizard/${encodeURIComponent(jobId)}/commit`, {
      method: "POST",
    }),
  rollbackImportWizard: (jobId: string) =>
    request<ImportWizardJobItem>(`/api/v1/imports/wizard/${encodeURIComponent(jobId)}/rollback`, {
      method: "POST",
    }),

  createUser: (payload: CreateUserRequest) =>
    request<CreateUserResponse>("/api/v1/users", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateUserRole: (userId: string, payload: UpdateUserRoleRequest) =>
    request<AuthUserSummary>(`/api/v1/users/${encodeURIComponent(userId)}/role`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  replaceUserScopes: (userId: string, payload: UpdateUserScopesRequest) =>
    request<AuthUserSummary>(`/api/v1/users/${encodeURIComponent(userId)}/scopes`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  updateUserStatus: (userId: string, payload: UserStatusUpdateRequest) =>
    request<AuthUserSummary>(`/api/v1/users/${encodeURIComponent(userId)}/status`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  resetUser2fa: (userId: string) =>
    request<TwoFactorResetResponse>(`/api/v1/users/${encodeURIComponent(userId)}/reset-2fa`, {
      method: "POST",
    }),
  listTargetUserSessions: (userId: string) =>
    request<SessionListResponse>(`/api/v1/users/${encodeURIComponent(userId)}/sessions`),
  forceSignoutUser: (userId: string) =>
    request<MessageResponse>(`/api/v1/users/${encodeURIComponent(userId)}/sessions`, {
      method: "DELETE",
    }),

  downloadBinary: async (fullUrlOrPath: string, fallbackFilename: string): Promise<void> => {
    const url = fullUrlOrPath.startsWith("http") ? fullUrlOrPath : `${getApiOrigin()}${fullUrlOrPath}`;
    let res = await fetch(url, { credentials: "include", cache: "no-store" });
    if (res.status === 401 && (await tryRefreshSession())) {
      res = await fetch(url, { credentials: "include", cache: "no-store" });
    }
    if (!res.ok) {
      const errPayload = (await res.json().catch(() => ({}))) as { detail?: string };
      throw new ApiError(errPayload.detail || `Download failed (${res.status})`, res.status);
    }
    const blob = await res.blob();
    const disp = res.headers.get("content-disposition") || "";
    const match = disp.match(/filename="?([^"]+)"?/i);
    const filename = match?.[1] || fallbackFilename;
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(objUrl);
  },

  // Prompt 9 Godavari-Krishna Inter-Basin Transfer Scenario APIs
  listTransferPresets: () => request<TransferPresetItem[]>("/api/v1/transfer/presets"),
  getTransferPrecheck: (params: {
    district_lgd?: number;
    season?: string;
    year?: number;
  } = {}) => {
    const sp = new URLSearchParams();
    if (params.district_lgd !== undefined) sp.set("district_lgd", String(params.district_lgd));
    if (params.season) sp.set("season", params.season);
    if (params.year !== undefined) sp.set("year", String(params.year));
    const q = sp.toString();
    return request<TransferPrecheckResponse>(`/api/v1/transfer/precheck${q ? `?${q}` : ""}`);
  },
  listTransferScenarioSets: (params: { district_lgd?: number; limit?: number } = {}) => {
    const sp = new URLSearchParams();
    if (params.district_lgd !== undefined) sp.set("district_lgd", String(params.district_lgd));
    if (params.limit !== undefined) sp.set("limit", String(params.limit));
    const q = sp.toString();
    return request<TransferScenarioSetItem[]>(`/api/v1/transfer/scenario-sets${q ? `?${q}` : ""}`);
  },
  createTransferScenarioSet: (payload: TransferScenarioSetCreateRequest) =>
    request<TransferScenarioSetItem>("/api/v1/transfer/scenario-sets", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getTransferScenarioSet: (setId: string) =>
    request<TransferScenarioSetItem>(`/api/v1/transfer/scenario-sets/${encodeURIComponent(setId)}`),
  runTransferScenarioSet: (setId: string, sync = true) =>
    request<TransferScenarioSetStatusResponse>(
      `/api/v1/transfer/scenario-sets/${encodeURIComponent(setId)}/run?sync=${sync ? "true" : "false"}`,
      { method: "POST" }
    ),
  getTransferScenarioSetStatus: (setId: string) =>
    request<TransferScenarioSetStatusResponse>(
      `/api/v1/transfer/scenario-sets/${encodeURIComponent(setId)}/status`
    ),
  getTransferScenario: (scenarioId: string) =>
    request<TransferScenarioItem>(`/api/v1/transfer/scenarios/${encodeURIComponent(scenarioId)}`),
  getTransferScenarioImpact: (scenarioId: string, basin: "godavari" | "krishna") =>
    request<TransferImpactResponse>(
      `/api/v1/transfer/scenarios/${encodeURIComponent(scenarioId)}/impact?basin=${basin}`
    ),
  getTransferScenarioSensitivity: (scenarioId: string, recompute = false) =>
    request<TransferSensitivityReport>(
      `/api/v1/transfer/scenarios/${encodeURIComponent(scenarioId)}/sensitivity${recompute ? "?recompute=true" : ""}`
    ),
  getTransferScenarioLegalCompliance: (scenarioId: string) =>
    request<{
      scenario_id: string;
      scenario_code: string;
      feasibility_status: string;
      legal_compliance: LegalComplianceReport;
      is_demo: boolean;
      notice: string;
    }>(`/api/v1/transfer/scenarios/${encodeURIComponent(scenarioId)}/legal-compliance`),
  markTransferScenarioRecommended: (
    scenarioId: string,
    payload: TransferMarkRecommendedRequest
  ) =>
    request<TransferScenarioItem>(
      `/api/v1/transfer/scenarios/${encodeURIComponent(scenarioId)}/mark-recommended`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  presentTransferScenarioToAuthority: (
    scenarioId: string,
    payload: TransferPresentToAuthorityRequest
  ) =>
    request<TransferScenarioItem>(
      `/api/v1/transfer/scenarios/${encodeURIComponent(scenarioId)}/present-to-authority`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  downloadTransferBriefPdf: async (setId: string, fallbackFilename?: string): Promise<void> => {
    const url = `${getApiOrigin()}/api/v1/transfer/scenario-sets/${encodeURIComponent(setId)}/brief`;
    const csrf = await ensureCsrf();
    const headers = new Headers();
    if (csrf) headers.set("X-CSRF-Token", csrf);
    let res = await fetch(url, {
      method: "POST",
      headers,
      credentials: "include",
      cache: "no-store",
    });
    if (res.status === 401 && (await tryRefreshSession())) {
      const nextCsrf = getCsrfToken();
      const retryHeaders = new Headers();
      if (nextCsrf) retryHeaders.set("X-CSRF-Token", nextCsrf);
      res = await fetch(url, {
        method: "POST",
        headers: retryHeaders,
        credentials: "include",
        cache: "no-store",
      });
    }
    if (!res.ok) {
      const errPayload = (await res.json().catch(() => ({}))) as { detail?: string };
      throw new ApiError(errPayload.detail || `Brief download failed (${res.status})`, res.status);
    }
    const blob = await res.blob();
    const disp = res.headers.get("content-disposition") || "";
    const match = disp.match(/filename="?([^"]+)"?/i);
    const filename = match?.[1] || fallbackFilename || `transfer-brief-${setId.slice(0, 8)}.pdf`;
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(objUrl);
  },

  // Prompt 10 IoT Telemetry, Groundwater Analytics & Multilingual Voice Assistant APIs
  ingestTelemetry: (payload: IoTIngestRequest, deviceToken?: string) =>
    request<IoTIngestResponse>("/api/v1/iot/ingest", {
      method: "POST",
      headers: deviceToken ? { "X-Device-Token": deviceToken } : undefined,
      body: JSON.stringify(payload),
    }),
  listDevices: (params?: { district_lgd?: number; device_type?: string; status?: string }) => {
    const sp = new URLSearchParams();
    if (params?.district_lgd !== undefined) sp.set("district_lgd", String(params.district_lgd));
    if (params?.device_type) sp.set("device_type", params.device_type);
    if (params?.status) sp.set("status", params.status);
    const qs = sp.toString();
    return request<IoTDeviceListResponse>(`/api/v1/iot/devices${qs ? `?${qs}` : ""}`);
  },
  getDevice: (deviceId: string) =>
    request<IoTDeviceDetailResponse>(`/api/v1/iot/devices/${encodeURIComponent(deviceId)}`),
  getDeviceReadings: (deviceId: string, resolution: "raw" | "hourly" | "daily" = "daily", limit = 200) =>
    request<Record<string, unknown>>(
      `/api/v1/iot/devices/${encodeURIComponent(deviceId)}/readings?resolution=${resolution}&limit=${limit}`
    ),
  registerDevice: (payload: DeviceRegisterRequest) =>
    request<DeviceRegisterResponse>("/api/v1/iot/devices", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  addCalibration: (deviceId: string, payload: DeviceCalibrationCreateRequest) =>
    request<Record<string, unknown>>(`/api/v1/iot/devices/${encodeURIComponent(deviceId)}/calibrations`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateDeviceStatus: (deviceId: string, payload: DeviceStatusUpdateRequest) =>
    request<Record<string, unknown>>(`/api/v1/iot/devices/${encodeURIComponent(deviceId)}/status`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  listQcQueue: (qualityFilter: "suspect" | "bad" | "all" = "suspect") =>
    request<IoTQcReadingItem[]>(`/api/v1/iot/qc-queue?quality_filter=${qualityFilter}`),
  reviewQcReading: (readingId: string, payload: ReadingQCReviewRequest) =>
    request<{ id: string; quality: string; review_status: string; review_notes: string }>(
      `/api/v1/iot/readings/${encodeURIComponent(readingId)}/review`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  listDeadLetters: (limit = 50) =>
    request<IoTDeadLetterItem[]>(`/api/v1/iot/dead-letters?limit=${limit}`),
  exportIotUrl: (format: "csv" | "xlsx" = "csv", deviceCode?: string) =>
    `${getApiOrigin()}/api/v1/iot/export?format=${format}${deviceCode ? `&device_code=${encodeURIComponent(deviceCode)}` : ""}`,

  listGwStations: (districtLgd?: number) =>
    request<{ district_lgd: number | null; station_count: number; stations: GroundwaterTrendsResponse["stations"]; is_demo: boolean }>(
      `/api/v1/groundwater/stations${districtLgd !== undefined ? `?district_lgd=${districtLgd}` : ""}`
    ),
  getGwStationSeries: (stationId: string, days = 240) =>
    request<GroundwaterStationSeriesResponse>(
      `/api/v1/groundwater/stations/${encodeURIComponent(stationId)}/series?days=${days}`
    ),
  getGwTrends: (districtLgd?: number) =>
    request<GroundwaterTrendsResponse>(
      `/api/v1/groundwater/trends${districtLgd !== undefined ? `?district_lgd=${districtLgd}` : ""}`
    ),
  getGwLevelChangeMap: (districtLgd?: number, method: "kriging" | "idw" = "kriging") => {
    const sp = new URLSearchParams({ method });
    if (districtLgd !== undefined) sp.set("district_lgd", String(districtLgd));
    return request<LevelChangeSurfaceResponse>(`/api/v1/groundwater/maps/level-change?${sp.toString()}`);
  },
  getGwRechargeEstimate: (districtLgd = 510, durationDays = 90) =>
    request<RechargeEstimateResponse>(
      `/api/v1/groundwater/recharge-estimate?district_lgd=${districtLgd}&duration_days=${durationDays}`
    ),
  getGwFeedbackLoop: (districtLgd = 510) =>
    request<AllocationFeedbackLoopResponse>(`/api/v1/groundwater/feedback-loop?district_lgd=${districtLgd}`),
  listAqParams: (districtLgd?: number) =>
    request<AquiferParameterItem[]>(
      `/api/v1/groundwater/parameters${districtLgd !== undefined ? `?district_lgd=${districtLgd}` : ""}`
    ),
  upsertAqParams: (payload: AquiferParameterUpdateRequest) =>
    request<AquiferParameterItem>("/api/v1/groundwater/parameters", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  listGwThresholds: () => request<GroundwaterStressThresholdItem[]>("/api/v1/groundwater/thresholds"),
  updateGwThreshold: (category: string, payload: GroundwaterThresholdUpdateRequest) =>
    request<GroundwaterStressThresholdItem>(
      `/api/v1/groundwater/thresholds/${encodeURIComponent(category)}`,
      { method: "PUT", body: JSON.stringify(payload) }
    ),

  listAssistantTools: () => request<AssistantToolDoc[]>("/api/v1/assistant/tools"),
  assistantChat: (payload: AssistantChatRequest) =>
    request<AssistantChatResponse>("/api/v1/assistant/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  assistantVoice: (opts: {
    audioBlob?: Blob;
    transcript_hint?: string;
    locale?: "en" | "te" | "hi" | "ta";
    session_id?: string;
    low_bandwidth?: boolean;
    speed?: number;
    retain_audio_consent?: boolean;
  }) => {
    const fd = new FormData();
    if (opts.audioBlob) fd.append("audio_file", opts.audioBlob, "voice.webm");
    if (opts.transcript_hint) fd.append("transcript_hint", opts.transcript_hint);
    if (opts.locale) fd.append("locale", opts.locale);
    if (opts.session_id) fd.append("session_id", opts.session_id);
    if (opts.low_bandwidth !== undefined) fd.append("low_bandwidth", String(opts.low_bandwidth));
    if (opts.speed !== undefined) fd.append("speed", String(opts.speed));
    fd.append("retain_audio_consent", String(Boolean(opts.retain_audio_consent)));
    return request<AssistantChatResponse>("/api/v1/assistant/voice", { method: "POST", body: fd });
  },
  submitAssistantFeedback: (payload: AssistantFeedbackRequest) =>
    request<{ id: string; recorded: boolean }>("/api/v1/assistant/feedback", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getAssistantAnalytics: () => request<AssistantAnalyticsResponse>("/api/v1/assistant/analytics"),
};
