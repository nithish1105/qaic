# Q-WATER AP — Total Project Design Review (PDR)

**Version:** `0.4.0` · **Date:** `2026-12-18` · **Target Status:** Production-Ready Classical Architecture + **QAIC Level 2 Simulator Verified** (+ Documented Level 3 QPU Pathway)  
**Presentation Deck PDF:** [`QWATER_AP_PDR_PRESENTATION.pdf`](./QWATER_AP_PDR_PRESENTATION.pdf)

> **Operational & Governance Principle:** Q-WATER AP is a strict **decision-support and recommendation platform**. It does **not** actuate dams, barrages, pumps, or canal gates automatically. Every approved irrigation schedule requires named official sign-off in the immutable audit ledger.

---

## 1. Executive Overview & Problem Statement

Across Andhra Pradesh's major canal commands (including the **Krishna Delta / Prakasam Barrage** and the **Godavari–Krishna** transfer corridor), irrigation governance faces four structural pain points during water-deficit seasons:
1. **Head–Tail Deprivation:** Head-reach villages consume up to 100% of irrigation demand while tail-end villages experience severe shortages, compounded by `10–30%` downstream canal conveyance losses.
2. **Siloed Agronomy vs. Operations:** Village crop evapotranspiration ($\text{ET}_c = K_c \cdot \text{ET}_0$), rainfall scenarios, soil moisture, and groundwater tables are rarely coupled into weekly water releases.
3. **Opaque Adjustments & Weak Traceability:** Farmers lack accessible regional-language status tracking (`EN/TE/HI/TA`) or structured distress escalation, while administrators lack binding-constraint explanations and shadow prices.
4. **Combinatorial Hardness at Scale:** Adding discrete canal-rotation decisions (warabandi gates), tiered rationing, and pairwise equity terms ($\sum_{i<j}(d_i - d_j)^2$) motivates hybrid classical MILP + experimental quantum QUBO/QAOA research.

**Design Goal:** Unify physics-grounded water accounting, exact global MILP optimization, inter-basin scenario comparison, IoT/groundwater analytics, offline-first mobile citizen reporting, and a transparent simulator-verified QAOA research track behind Zero-Trust RBAC and cryptographic auditing.

---

## 2. End-to-End System Architecture

```mermaid
flowchart LR
    Citizen["Public & 360px Farmer PWA (EN/TE/HI/TA)"] --> Proxy["Caddy TLS / Next.js 16 Proxy"]
    Admin["Admin Portal (RBAC + TOTP 2FA)"] --> Proxy
    IoT["IoT Gateways / Sensors"] -->|MQTTS or HTTP| Mosq["Mosquitto Broker"]

    Proxy --> Web["Next.js 16 Web App (:3005)"]
    Proxy --> API["FastAPI REST + SSE (:8000, 27 v1 modules)"]
    Mosq --> Ingest["IoT Ingestion Worker"]

    API --> DB[("PostgreSQL 16 + PostGIS + TimescaleDB")]
    API --> Redis[("Redis 7 Cache + Arq Queue")]
    Worker["Arq Worker (MILP / QAOA / FAO-56 / Transfer / Retention)"] --> DB
    Ingest --> DB
    Prom["Prometheus + Grafana"] --> API
```

### Key Codebase Layers
- **Frontend (`/frontend`, Next.js 16.4.6 + React 19 + Tailwind CSS):** 34 routes across public landing (`/`), interactive GIS (` /map`), login (`/login`), Admin Governance Portal (`/admin/*` — 14 sections), and 360px offline-capable Farmer PWA (`/farmer/*` — 6 sections) + custom `error`, `not-found`, and `offline` pages. Visualizations powered by MapLibre (`PMTiles`), Three.js (with adaptive DPR + reduced-motion fallback), Recharts, and D3.
- **Backend (`/server/app`, FastAPI + Pydantic v2 + SQLAlchemy Async + Alembic `001..009`):** 27 v1 API route modules (`175` OpenAPI paths) separating authentication/RBAC, spatial hierarchy, water network graph, FAO-56 demand, ML model registry, MILP + QAOA optimizer, Godavari–Krishna transfers, IoT/groundwater, OCR, grounded assistant, and PDF/XLSX/CSV reporting.
- **Data & Infrastructure:** PostgreSQL 16 + PostGIS + TimescaleDB (with SQLite + FakeRedis dev fallback), Redis 7 read-through caching + `ETag` `304` responses, Mosquitto MQTT broker, Prometheus + Grafana provisioning, multi-stage non-root Dockerfiles (`docker-compose.prod.yml`), and validated Kubernetes/Helm manifests (`deploy/`).

---

## 3. Core Functional Subsystems (Prompts 1–10 + ML + QAIC)

### A. Spatial Boundaries & Validated Canal Network (`/map`, `/admin/network`)
- **AP Spatial Hierarchy:** Supports all `26` districts and LGD mandal/village hierarchies; bundled village boundary polygons for **Krishna (`LGD 510`)** and approximate mandal/centroid fallbacks elsewhere clearly labelled.
- **Canal Graph & Validation:** Models reservoirs, junctions, canal reaches (`water_nodes`, `water_edges`), head/middle/tail classifications, path conveyance loss coefficients, and legal/environmental bounds (`legal_constraints`).

### B. Security, RBAC & Tamper-Evident Audit Ledger
- **Authentication:** Argon2id password hashing + mandatory PyOTP 2FA (`officials`), OTP flow (`farmers`), rotating HttpOnly JWTs, and double-submit CSRF checks.
- **Authorization & Privacy:** Strict RBAC across `super_admin`, `water_admin`, `analyst`, `auditor`, and `farmer` (strict own-village IDOR isolation). Image uploads stripped of EXIF GPS/metadata via Pillow; PDF uploads screened for embedded scripts/JavaScript; outbound webhook URLs validated against SSRF (`url_safety.py`).
- **Audit Integrity:** Append-only database triggers paired with canonical JSON SHA-256 hash chaining (`verify-audit-chain` CLI verified `197` entries intact).

### C. FAO-56 Crop-Water Demand & Honest ML Pipeline (`server/app/demand/`, `server/ml/`)
- **Physics Source of Truth (`fao56.py`):** Daily Penman–Monteith reference evapotranspiration ($\text{ET}_0$) with Hargreaves–Samani lower-confidence fallback; climate-adjusted stage $K_c$ coefficients; USDA SCS and fixed-percentage effective rainfall; paddy land-preparation & percolation additions; conveyance loss grossing-up (`at-field` $\to$ `at-source`); drinking-water/non-ag priority classes; Dry / Normal / Wet demand scenarios.
- **Honest ML Acceptance Gate (`reports/training_summary.md`):** Candidates are evaluated with strict time-aware / spatial splits and registered **only** when held-out MAE beats the best baseline by more than CV fold noise (never auto-activated). With current datasets (`SHA-256: 4e2de4b5...`), RF Demand Surrogate (`MAE 15,770.5` vs `20,290.1` persistence, fold noise `8,052.4`), AP Rainfall Trend (`<5` years history vs 20-year WMO standard), and Groundwater Forecast (`MAE 1.539` vs `1.500`) remain honestly `rejected` / non-validated, defaulting safely to FAO-56 physics.

### D. Classical MILP Optimizer (`server/app/optimizer/classical_milp.py`)
- **Primary Engine (`HighsMilpSolver`):** Solves continuous/MILP multi-period network flow with node mass balance, edge capacities, optional binary warabandi canal gates, reservoir dynamics ($S_t = S_{t-1} + I_t - r_t - E_t$), carryover floors, priority tiers, tribunal limits, and approved farmer petitions.
- **Selectable Equity Metrics (`fairness.py`):** **Max–Min Fairness**, **Head–Tail Disparity** ($\bar{d}_{\text{tail}} - \bar{d}_{\text{head}}$), **Gini Coefficient**, and **Proportional Fair**.
- **Governance & Explanations:** Exposes dual shadow prices, rule-based plain-language shortage explanations, immutable `water_admin` approvals (plus optional 2-person sign-off), and downloadable official PDFs (`fpdf2`).

### E. Experimental Quantum Track (`quantum_qubo.py` & `qaoa_runner.py` — QAIC Level 2)
- **Reduced QUBO Formulation (`<= 24` Qubits):** Discretizes $N_v \in [2, 10]$ villages across $L \in [2, 4]$ tiers and $T \in \{1, 2\}$ periods using one-hot allocation qubits $q_{v,t,l}$ ($\lambda_{\text{onehot}} = 4.0 S_{\text{obj}}$) plus binary power-of-two supply slack qubits $s_{t,k}$ ($\lambda_{\text{supply}} = 2.5 S_{\text{obj}}$).
- **Ising & QAOA Pipeline:** `qubo_to_ising_op()` maps $x_i = (1 - Z_i)/2$ into Qiskit `SparsePauliOp` ($\hat{H}_C$). `QAOA` (`qiskit==2.6.3`) executes `StatevectorSampler` & noisy `AerSamplerV2` (`COBYLA`/`SPSA`), records native `1Q`/`2Q` gate counts and heavy-hex `CouplingMap` SWAP overhead, and applies deterministic constraint repair (`decode_and_repair_bitstring()`).
- **Observed 12-Qubit Results (`4V × 2L × 1T`, `p=2`, `COBYLA`, `seed=42`):**
  - HiGHS MILP (`5.53 ms`) and $2^{12}$ brute-force QUBO both match exact objective **`0.384733`** (`0.00%` QAOA post-repair gap vs. Greedy `0.446696` and SA `0.557548`).
  - Logical transpilation (`depth 39`, `288` 1Q + `264` 2Q `cx` = `552` gates) inflates under 19-qubit heavy-hex routing to **`depth 340` (`8.7×`), `+117 SWAPs`, `571 cx` (`2.2×`)**.
  - Ideal vs. Noisy Aer (`0.8%` 1Q / `2.5%` 2Q depolarizing): mean $\langle \hat{H}_C \rangle$ shifts **`+120.73`** (`226.30 -> 347.03`), raw feasibility drops **`23.83% -> 3.12%` (`-20.71` pts)**; deterministic repair recovers `100.0%` validity.
- **Scaling Verdict (`9–16Q`, `p=1`):** MILP solves in `1.27–13.81 ms` (`72×–493×` faster than simulated QAOA `172–6812 ms`), while raw feasibility falls to `0.0%` at `16Q`, establishing the empirical basis for Level 3 $XY$-mixer compression (`07_level3_hardware_pathway.md`).

### F. Transfer Scenarios, IoT/Groundwater, Farmer PWA, OCR & Grounded Voice Assistant
- **Godavari–Krishna Transfers (`server/app/transfer/`):** Evaluates `"No transfer"` baseline alongside conservative/moderate/optimal/custom profiles across `3×3` dry/normal/wet basin matrices with mandatory donor-basin protection and PDF decision briefs.
- **IoT & Groundwater (`server/app/iot/`, `groundwater/analytics.py`):** MQTTS/HTTP sensor ingestion preserving raw + calibrated readings, QC flags, Mann–Kendall/Sen's slope trends, ordinary kriging surfaces, and strictly caveated Water-Table Fluctuation recharge.
- **Farmer PWA & Assistive AI (`frontend/src/app/farmer/`, `server/app/ocr/`, `assistant/`):** 360px offline-tolerant PWA in `EN/TE/HI/TA`, Soil Health Card image QC & regex/layout extraction, neutral rule-based request evidence summary, and read-only grounded voice assistant bounded strictly to authorized user API tools.

---

## 4. Verification Summary & Production Readiness

| Gate / Benchmark | Observed Outcome |
|---|---|
| `make verify` (Local Quality Gates) | **10/10 runnable gates PASS** (`mypy` 160 files `0` errors, `68 passed` full `pytest` suite, `939` keys × 4 locales i18n check, Docker/K8s/Helm syntax, OpenAPI `175` paths, `197`-entry audit chain intact, SQLite backup/restore, `tsc --noEmit`, `eslint .`, async load test). `5` absent host CLIs (`docker`, `gitleaks`, `trivy`, `k6`, `lighthouse`) skipped. |
| Quantum Unit & API Tests | `4 passed in 18.78s` (`test_quantum_qubo_qaoa_and_benchmarks.py`). |
| Concurrency & Latency (`scripts/load_test.py`) | 500 concurrent reads at **`776.2 req/s`** (`p50 52.62 ms`, `0.0%` err); IoT burst **`1,408.8 readings/s`** (`0/625` err); `10/10` slow SQL queries indexed (`Migration 009`). |
| Frontend Build & Security Scans | `npm audit` `0` vulns; Python AST static check `0` findings; Chromium `/farmer` `LCP 224 ms`, `CLS 0.0008`, `202.8 KB` transferred JS (`>150 KB` aspirational budget). Standalone `next build` stalled >2m in Turbopack and was cancelled cleanly (`tsc` & `eslint` pass). |
