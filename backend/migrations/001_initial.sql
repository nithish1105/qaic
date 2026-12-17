CREATE EXTENSION IF NOT EXISTS postgis;
CREATE TABLE IF NOT EXISTS roles (
  code varchar(24) PRIMARY KEY, name varchar(80) NOT NULL, permissions jsonb NOT NULL DEFAULT '[]'::jsonb
);
INSERT INTO roles(code,name,permissions) VALUES
 ('admin','Administrator','["read_network","run_optimization","review_requests","manage_users","view_audit"]'),
 ('farmer','Farmer','["read_own_village","submit_request","read_own_request"]')
ON CONFLICT (code) DO NOTHING;
CREATE TABLE districts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), code varchar(40) UNIQUE NOT NULL, name varchar(120) NOT NULL,
  source_name text, source_url text, source_collected_at timestamptz, boundary geometry(MultiPolygon,4326), data_status varchar(32) NOT NULL DEFAULT 'unverified'
);
CREATE INDEX ix_districts_boundary ON districts USING GIST(boundary);
CREATE TABLE mandals (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), code varchar(40) UNIQUE NOT NULL, name varchar(120) NOT NULL,
  district_id uuid NOT NULL REFERENCES districts(id), source_name text, boundary geometry(MultiPolygon,4326), data_status varchar(32) NOT NULL DEFAULT 'unverified'
);
CREATE INDEX ix_mandals_district ON mandals(district_id);
CREATE INDEX ix_mandals_boundary ON mandals USING GIST(boundary);
CREATE TABLE villages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), code varchar(40) UNIQUE NOT NULL, name varchar(160) NOT NULL,
  mandal_id uuid NOT NULL REFERENCES mandals(id), district_id uuid NOT NULL REFERENCES districts(id),
  boundary geometry(MultiPolygon,4326), centroid geometry(Point,4326), source_name text, source_url text,
  data_status varchar(32) NOT NULL DEFAULT 'unverified', created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_villages_mandal ON villages(mandal_id);
CREATE INDEX ix_villages_district ON villages(district_id);
CREATE INDEX ix_villages_boundary ON villages USING GIST(boundary);
CREATE INDEX ix_villages_centroid ON villages USING GIST(centroid);
CREATE TABLE users (
  id bigserial PRIMARY KEY, email varchar(254) UNIQUE NOT NULL, password_hash varchar(256) NOT NULL,
  role varchar(24) NOT NULL REFERENCES roles(code), village_id varchar(80) REFERENCES villages(code), active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_users_role_village ON users(role,village_id);
CREATE TABLE water_sources (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), code varchar(80) UNIQUE NOT NULL, name varchar(160) NOT NULL,
  basin varchar(40) NOT NULL, source_type varchar(40) NOT NULL, location geometry(Point,4326), operational_status varchar(32) NOT NULL,
  data_source text, observed_at timestamptz, quality_status varchar(32) NOT NULL DEFAULT 'unverified'
);
CREATE INDEX ix_water_sources_location ON water_sources USING GIST(location);
CREATE TABLE reservoirs (
  source_id uuid PRIMARY KEY REFERENCES water_sources(id), storage_mcm double precision NOT NULL CHECK(storage_mcm>=0),
  minimum_reserve_mcm double precision NOT NULL CHECK(minimum_reserve_mcm>=0), drinking_reserve_mcm double precision NOT NULL DEFAULT 0,
  environmental_release_mcm double precision NOT NULL DEFAULT 0, release_limit_mcm double precision NOT NULL CHECK(release_limit_mcm>=0),
  measured_at timestamptz, measurement_source text
);
CREATE TABLE rivers (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), code varchar(80) UNIQUE NOT NULL, name varchar(160) NOT NULL,
  basin varchar(40) NOT NULL, centerline geometry(MultiLineString,4326), capacity_mcm double precision, status varchar(32) NOT NULL DEFAULT 'unknown'
);
CREATE INDEX ix_rivers_geom ON rivers USING GIST(centerline);
CREATE TABLE canals (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), code varchar(80) UNIQUE NOT NULL, name varchar(160) NOT NULL,
  canal_type varchar(40) NOT NULL, centerline geometry(MultiLineString,4326), capacity_mcm double precision NOT NULL CHECK(capacity_mcm>=0),
  loss_fraction double precision NOT NULL CHECK(loss_fraction>=0 AND loss_fraction<1), status varchar(32) NOT NULL,
  seasonal_restrictions jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX ix_canals_geom ON canals USING GIST(centerline);
CREATE TABLE network_edges (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), code varchar(80) UNIQUE NOT NULL, from_source_id uuid REFERENCES water_sources(id),
  from_node_code varchar(80), to_source_id uuid REFERENCES water_sources(id), to_village_id uuid REFERENCES villages(id), to_node_code varchar(80),
  river_id uuid REFERENCES rivers(id), canal_id uuid REFERENCES canals(id), edge_type varchar(40) NOT NULL,
  capacity_mcm double precision NOT NULL CHECK(capacity_mcm>=0), loss_fraction double precision NOT NULL CHECK(loss_fraction>=0 AND loss_fraction<1),
  operational_status varchar(32) NOT NULL, delay_hours double precision, seasonal_restrictions jsonb NOT NULL DEFAULT '{}'::jsonb,
  CHECK((from_source_id IS NOT NULL OR from_node_code IS NOT NULL) AND (to_source_id IS NOT NULL OR to_village_id IS NOT NULL OR to_node_code IS NOT NULL))
);
CREATE INDEX ix_network_edges_from ON network_edges(from_source_id,from_node_code);
CREATE INDEX ix_network_edges_to ON network_edges(to_source_id,to_village_id,to_node_code);
CREATE TABLE crop_types (
  id bigserial PRIMARY KEY, code varchar(60) UNIQUE NOT NULL, name varchar(100) NOT NULL, kc_coefficients jsonb NOT NULL,
  source_reference text NOT NULL, source_version varchar(80), configurable boolean NOT NULL DEFAULT true
);
CREATE TABLE crop_calendars (
  id bigserial PRIMARY KEY, crop_id bigint NOT NULL REFERENCES crop_types(id), district_id uuid REFERENCES districts(id),
  season varchar(40) NOT NULL, sowing_start date, sowing_end date, stage_windows jsonb NOT NULL DEFAULT '{}'::jsonb,
  source_reference text, validated boolean NOT NULL DEFAULT false
);
CREATE TABLE cultivated_areas (
  id bigserial PRIMARY KEY, village_id uuid NOT NULL REFERENCES villages(id), crop_id bigint NOT NULL REFERENCES crop_types(id),
  season varchar(40) NOT NULL, area_ha double precision NOT NULL CHECK(area_ha>=0), source_name text NOT NULL,
  observed_at timestamptz, quality_status varchar(32) NOT NULL DEFAULT 'unverified'
);
CREATE TABLE weather_observations (
  id bigserial PRIMARY KEY, village_id uuid REFERENCES villages(id), station_code varchar(80), observed_at timestamptz NOT NULL,
  et0_mm_day double precision, rainfall_mm double precision, temperature_c double precision, wind_2m_m_s double precision,
  source_name text NOT NULL, quality_status varchar(32) NOT NULL DEFAULT 'unverified'
);
CREATE TABLE soil_observations (
  id bigserial PRIMARY KEY, village_id uuid NOT NULL REFERENCES villages(id), observed_at timestamptz NOT NULL,
  ph double precision, ec_ds_m double precision, organic_carbon_pct double precision, nitrogen_kg_ha double precision,
  phosphorus_kg_ha double precision, potassium_kg_ha double precision, texture varchar(80), moisture_pct double precision,
  source_name text NOT NULL, quality_status varchar(32) NOT NULL DEFAULT 'unverified'
);
CREATE TABLE sensor_devices (
  id bigserial PRIMARY KEY, device_code varchar(80) UNIQUE NOT NULL, device_type varchar(60) NOT NULL,
  village_id uuid REFERENCES villages(id), location geometry(Point,4326), status varchar(32) NOT NULL,
  last_received_at timestamptz, gateway_code varchar(80), metadata jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX ix_sensor_devices_location ON sensor_devices USING GIST(location);
CREATE TABLE groundwater_observations (
  id bigserial PRIMARY KEY, device_id bigint REFERENCES sensor_devices(id), village_id uuid REFERENCES villages(id),
  observed_at timestamptz NOT NULL, water_level_m_bgl double precision, groundwater_pressure_kpa double precision,
  estimated_recharge_m3 double precision, recharge_model_version varchar(80), aquifer_properties jsonb,
  source_name text NOT NULL, quality_status varchar(32) NOT NULL DEFAULT 'unverified',
  CHECK(estimated_recharge_m3 IS NULL OR recharge_model_version IS NOT NULL)
);
CREATE TABLE sensor_observations (
  id bigserial PRIMARY KEY, device_id varchar(80) NOT NULL, device_code varchar(80), observation_type varchar(80) NOT NULL,
  value double precision NOT NULL, unit varchar(40) NOT NULL, village_id varchar(80) REFERENCES villages(code),
  observed_at timestamptz NOT NULL, source varchar(80) NOT NULL, source_name varchar(80), quality_status varchar(32) NOT NULL DEFAULT 'unverified'
);
CREATE INDEX ix_sensor_observations_device_time ON sensor_observations(device_id,observed_at DESC);
CREATE TABLE water_availability (
  id bigserial PRIMARY KEY, source_id uuid REFERENCES water_sources(id), village_id uuid REFERENCES villages(id),
  period_start date NOT NULL, period_end date NOT NULL, volume_mcm double precision NOT NULL CHECK(volume_mcm>=0),
  source_name text NOT NULL, observed_at timestamptz, quality_status varchar(32) NOT NULL DEFAULT 'unverified'
);
CREATE TABLE water_demands (
  id bigserial PRIMARY KEY, village_id uuid NOT NULL REFERENCES villages(id), crop_id bigint REFERENCES crop_types(id),
  period_start date NOT NULL, period_end date NOT NULL, area_ha double precision, et0_mm_day double precision,
  etc_mm double precision, effective_rain_mm double precision, net_irrigation_mm double precision, demand_mcm double precision NOT NULL CHECK(demand_mcm>=0),
  method varchar(80) NOT NULL, assumptions jsonb NOT NULL DEFAULT '[]'::jsonb, data_quality varchar(32) NOT NULL DEFAULT 'unverified'
);
CREATE TABLE optimization_runs (
  id bigserial PRIMARY KEY, run_id varchar(80) UNIQUE NOT NULL, run_code varchar(80) UNIQUE, actor_id bigint REFERENCES users(id), method varchar(32) NOT NULL,
  status varchar(32) NOT NULL, scenario jsonb NOT NULL DEFAULT '{}'::jsonb, input_snapshot jsonb NOT NULL, output_snapshot jsonb,
  created_at timestamptz NOT NULL DEFAULT now(), completed_at timestamptz
);
CREATE TABLE qubo_models (
  id bigserial PRIMARY KEY, run_id bigint NOT NULL REFERENCES optimization_runs(id) ON DELETE CASCADE,
  variable_definition jsonb NOT NULL, objective_document text NOT NULL, penalty_weight double precision NOT NULL,
  qubo_matrix jsonb NOT NULL, ising_hamiltonian text, limitations jsonb NOT NULL DEFAULT '[]'::jsonb
);
CREATE TABLE qaoa_results (
  id bigserial PRIMARY KEY, run_id bigint NOT NULL REFERENCES optimization_runs(id) ON DELETE CASCADE,
  simulator varchar(120) NOT NULL, reps integer NOT NULL, maxiter integer NOT NULL, objective_value double precision,
  allocations jsonb NOT NULL, feasible boolean NOT NULL, violations jsonb NOT NULL DEFAULT '[]'::jsonb, execution_ms double precision
);
CREATE TABLE classical_benchmark_results (
  id bigserial PRIMARY KEY, run_id bigint NOT NULL REFERENCES optimization_runs(id) ON DELETE CASCADE,
  solver varchar(120) NOT NULL, status varchar(40) NOT NULL, objective_value double precision,
  allocations jsonb NOT NULL, feasible boolean NOT NULL, violations jsonb NOT NULL DEFAULT '[]'::jsonb, execution_ms double precision
);
CREATE TABLE water_allocations (
  id bigserial PRIMARY KEY, village_id uuid NOT NULL REFERENCES villages(id), run_id bigint REFERENCES optimization_runs(id),
  period_start date NOT NULL, period_end date NOT NULL, allocated_mcm double precision NOT NULL CHECK(allocated_mcm>=0),
  method varchar(40) NOT NULL, status varchar(32) NOT NULL DEFAULT 'proposed', reviewed_by bigint REFERENCES users(id), reviewed_at timestamptz
);
CREATE TABLE reallocation_requests (
  id bigserial PRIMARY KEY, tracking_id varchar(32) UNIQUE NOT NULL, user_id bigint NOT NULL REFERENCES users(id),
  village_id varchar(80) NOT NULL REFERENCES villages(code), requested_mcm double precision NOT NULL CHECK(requested_mcm>0), reason text NOT NULL,
  status varchar(32) NOT NULL DEFAULT 'pending', evidence_assessment varchar(32), decision_reason text,
  document_name varchar(255), document_path varchar(512), ocr_text text, extracted_fields jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE uploaded_documents (
  id bigserial PRIMARY KEY, request_id bigint NOT NULL REFERENCES reallocation_requests(id) ON DELETE CASCADE,
  storage_key varchar(512) NOT NULL, original_name varchar(255) NOT NULL, content_type varchar(120) NOT NULL,
  size_bytes bigint NOT NULL CHECK(size_bytes>=0), sha256 varchar(64) NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE ocr_extractions (
  id bigserial PRIMARY KEY, document_id bigint NOT NULL REFERENCES uploaded_documents(id) ON DELETE CASCADE,
  engine varchar(120) NOT NULL, extracted_fields jsonb NOT NULL, raw_text text, validation_errors jsonb NOT NULL DEFAULT '[]'::jsonb,
  assessed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE administrative_decisions (
  id bigserial PRIMARY KEY, request_id bigint NOT NULL REFERENCES reallocation_requests(id), actor_id bigint NOT NULL REFERENCES users(id),
  decision varchar(32) NOT NULL, reason text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE audit_logs (
  id bigserial PRIMARY KEY, actor_id bigint REFERENCES users(id), action varchar(80) NOT NULL, entity_type varchar(80) NOT NULL,
  entity_id varchar(80) NOT NULL, details jsonb NOT NULL DEFAULT '{}'::jsonb, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_audit_logs_created ON audit_logs(created_at DESC);
CREATE TABLE notifications (
  id bigserial PRIMARY KEY, user_id bigint NOT NULL REFERENCES users(id), category varchar(60) NOT NULL,
  title varchar(160) NOT NULL, body text NOT NULL, read_at timestamptz, created_at timestamptz NOT NULL DEFAULT now()
);
