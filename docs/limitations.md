# Q-WATER AP — Known Limitations & Scope Boundaries

1. **No Physical Actuation or Real-Time SCADA Control**: Q-WATER AP is an advisory decision-support system only. Dam gates, canal head regulators, and pumping stations remain 100% under authorized human engineering control.
2. **Bundled Demo Telemetry & Sample Boundary Granularity**:
   - Full village polygon geometry (`hierarchy.json` + PMTiles) is bundled for sample district **Krishna (LGD 510)**; villages in other Andhra Pradesh districts fall back to enclosing mandal geometry or point centroids until full state village shapefiles are compiled (`scripts/build_tiles.mjs`).
   - Seeded reservoir inflows, piezometer hydrographs, crop acreage defaults, and weather baselines in local development carry `is_demo=true` / `demo_synthetic` tags.
3. **Experimental Quantum Track (Simulated Only)**:
   - QUBO/QAOA runs exclusively on reduced instances (`<= 24` qubits, bounded by `MAX_QAOA_QUBITS`) using Qiskit Aer / statevector simulation (`server/app/optimizer/qaoa_runner.py`). Classical HiGHS MILP always runs on the full operational network and matches or outperforms QAOA reliably. Real quantum hardware execution is disabled by default (`ENABLE_QUANTUM_HARDWARE_PROVIDER=false`).
4. **ML & OCR Validation Status**:
   - Because field-measured village-by-village irrigation delivery ground truth and consented real Soil Health Card scans are limited, ML demand refinements remain clearly flagged `"FAO-56-derived labels: not field validated"` / `"demo_validated_only"` until calibrated on real telemetry.
5. **Pluggable Notification & Weather Connectors**:
   - SMS, WhatsApp, Push, and Email default to console mock providers (`SMS_PROVIDER=console`, etc.); live NASA POWER / ERA5 / CHIRPS / STAC connectors default off (`ENABLE_LIVE_EXTERNAL_CONNECTORS=false`) for deterministic offline reliability.
6. **Local Host Verification Constraints (macOS Workstation)**:
   - `docker`, `kubectl`, `helm`, `kubeconform`, `k6`, `trivy`, `gitleaks`, `bandit`, `pip-audit`, `lighthouse`, and `psql` binaries are absent on the development host used for `0.4.0` verification. Compose/K8s/Helm syntax and non-root container definitions were validated via `scripts/validate_manifests.py`, frontend metrics via headless Chrome + CDP (`scripts/measure_frontend_perf.mjs`), and backend load via `scripts/load_test.py`; live container execution and third-party CLI security scans must run on a Docker/CI runner (`.github/workflows/ci.yml`).
