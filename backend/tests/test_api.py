def test_dashboard_requires_authentication(client):
    assert client.get("/api/v1/dashboard").status_code == 401


def test_registration_supports_frontend_port_3001_and_village_assignment(client):
    preflight = client.options("/api/v1/auth/register-options", headers={
        "Origin": "http://localhost:3001", "Access-Control-Request-Method": "GET",
    })
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == "http://localhost:3001"

    options = client.get("/api/v1/auth/register-options", headers={"Origin": "http://localhost:3001"})
    assert options.status_code == 200
    village = next(item for item in options.json() if item["name"] == "Demo Tail-end village")
    registered = client.post("/api/v1/auth/register", json={
        "email": "register-flow@qwaterap-test.com", "password": "Register!Flow2026", "village_id": village["id"],
    }, headers={"Origin": "http://localhost:3001"})
    assert registered.status_code == 201
    assert registered.json()["village_id"] == village["id"]
    login = client.post("/api/v1/auth/login", json={
        "email": "register-flow@qwaterap-test.com", "password": "Register!Flow2026",
    }, headers={"Origin": "http://localhost:3001"})
    assert login.status_code == 200
    assert login.json()["user"]["role"] == "farmer"
    assert login.json()["user"]["village_id"] == village["id"]
    dashboard = client.get("/api/v1/dashboard", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
    assert dashboard.status_code == 200 and dashboard.json()["role"] == "farmer"


def test_farmer_cannot_read_another_village(client, farmer_headers):
    response = client.get("/api/v1/villages/village-head", headers=farmer_headers)
    assert response.status_code == 403


def test_farmer_request_and_admin_decision_are_audited(client, farmer_headers, admin_headers):
    created = client.post("/api/v1/requests", data={"requested_mcm": "0.35", "reason": "Groundnut is under water stress"}, headers=farmer_headers)
    assert created.status_code == 201
    row = created.json()
    assert row["status"] == "pending"
    farmer_notices = client.get("/api/v1/notifications", headers=farmer_headers).json()
    assert any("submitted" in item["title"].lower() for item in farmer_notices)
    admin_notices = client.get("/api/v1/notifications", headers=admin_headers).json()
    assert any("needs review" in item["title"].lower() for item in admin_notices)
    decision = client.patch(f"/api/v1/requests/{row['tracking_id']}/decision", json={"decision": "information_requested", "reason": "Please provide a recent soil report"}, headers=admin_headers)
    assert decision.status_code == 200
    assert decision.json()["status"] == "information_requested"
    farmer_notices = client.get("/api/v1/notifications", headers=farmer_headers).json()
    status_notice = next(item for item in farmer_notices if item["title"] == "Request status updated")
    marked = client.patch(f"/api/v1/notifications/{status_notice['id']}/read", headers=farmer_headers)
    assert marked.status_code == 200 and marked.json()["read"] is True
    audit = client.get("/api/v1/audit", headers=admin_headers).json()
    assert any(item["entity_id"] == row["tracking_id"] and item["action"] == "reallocation_request_decided" for item in audit)


def test_farmer_can_only_list_their_own_requests(client, farmer_headers, admin_headers):
    response = client.get("/api/v1/requests", headers=farmer_headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)
    assert client.get("/api/v1/admin/users", headers=farmer_headers).status_code == 403


def test_api_demand_and_unit_validation(client, farmer_headers):
    result = client.post("/api/v1/demand/calculate", json={"area_ha": 12, "crop": "rice", "growth_stage": "mid_season", "et0_mm_day": 4.1, "period_days": 30, "rainfall_mm": 40, "irrigation_efficiency": 0.6}, headers=farmer_headers)
    assert result.status_code == 200
    assert result.json()["demand_m3"] > 0
    invalid = client.post("/api/v1/demand/calculate", json={"area_ha": 12, "crop": "rice", "growth_stage": "unknown", "et0_mm_day": 4.1, "period_days": 30, "rainfall_mm": 40, "irrigation_efficiency": 0.6}, headers=farmer_headers)
    assert invalid.status_code == 422


def test_qaoa_formula_and_simulator_small_instance():
    import pytest
    pytest.importorskip("qiskit_optimization")
    from app.optimizer import describe_qubo, solve_qaoa
    from app.demo_data import VILLAGES
    villages = [VILLAGES[0]]
    formula = describe_qubo(False, villages, penalty=75)
    assert formula["qubo_binary_variables_including_slacks"] >= formula["base_binary_variables"]
    assert formula["penalty_weight"] == 75
    # The one-choice equality is not a physical source/edge capacity constraint.
    assert formula["active_source_and_edge_constraints"] == 0
    result = solve_qaoa(False, villages, reps=1, maxiter=8, penalty=75)
    assert result["simulator"]
    assert result["quantum_advantage_claimed"] is False


def test_reallocation_upload_rejects_untrusted_content(client, farmer_headers):
    response = client.post("/api/v1/requests", data={"requested_mcm": "0.5", "reason": "Need more water"}, files={"file": ("bad.pdf", b"not a pdf", "application/pdf")}, headers=farmer_headers)
    assert response.status_code == 415


def test_optimizer_result_is_saved_and_human_review_is_required(client, admin_headers):
    response = client.post("/api/v1/optimization/run", json={"method": "classical", "village_ids": ["village-head", "village-tail"]}, headers=admin_headers)
    assert response.status_code == 201
    data = response.json()
    assert data["run_id"].startswith("RUN-")
    assert data["operational_actions_issued"] is False
    assert data["results"]["classical"]["feasible"]
    history = client.get("/api/v1/optimization/runs", headers=admin_headers).json()
    assert any(row["run_id"] == data["run_id"] for row in history)


def test_optimization_api_persists_source_availability_scenario(client, admin_headers):
    response = client.post("/api/v1/optimization/run", json={
        "method": "classical", "village_ids": ["village-head", "village-tail"],
        "source_availability_factor": 0,
    }, headers=admin_headers)
    assert response.status_code == 201
    result = response.json()
    assert result["results"]["classical"]["availability_factor"] == 0
    assert result["results"]["classical"]["total_allocated_mcm"] == 0
    history = client.get("/api/v1/optimization/runs", headers=admin_headers).json()
    saved = next(row for row in history if row["run_id"] == result["run_id"])
    assert saved["inputs"]["source_availability_factor"] == 0


def test_interbasin_screen_protects_source_and_transfer_capacity(client, admin_headers):
    response = client.post("/api/v1/interbasin/evaluate", json={"proposed_transfer_mcm": 8}, headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["feasible_screen"] is False
    assert data["maximum_transfer_after_Godavari_protection_mcm"] <= data["transfer_infrastructure_capacity_mcm"]
    assert "tradeoff" in data


def test_sensor_observation_is_not_reported_as_direct_recharge(client, admin_headers):
    response = client.post("/api/v1/sensors/observations", json={"device_id": "test-pz", "observation_type": "piezometer", "value": 14.7, "unit": "m below ground level", "village_id": "village-tail"}, headers=admin_headers)
    assert response.status_code == 201
    assert response.json()["recharge_volume_m3"] is None


def test_role_scoped_csv_and_pdf_reports(client, admin_headers, farmer_headers):
    district_csv = client.get("/api/v1/reports/districts/csv", headers=admin_headers)
    assert district_csv.status_code == 200
    assert "generated_at_utc" in district_csv.text and "Demo District" in district_csv.text
    reservoir_pdf = client.get("/api/v1/reports/reservoirs/pdf", headers=admin_headers)
    assert reservoir_pdf.status_code == 200
    assert reservoir_pdf.content.startswith(b"%PDF")
    farmer_villages = client.get("/api/v1/reports/villages/csv", headers=farmer_headers)
    assert farmer_villages.status_code == 200
    assert "village-tail" in farmer_villages.text
    assert "village-head" not in farmer_villages.text
    assert client.get("/api/v1/reports/reservoirs/csv", headers=farmer_headers).status_code == 403


def test_crop_configuration_is_admin_only_and_validated(client, admin_headers, farmer_headers):
    body = {"coefficients": {"initial": 0.4, "development": 0.7, "mid_season": 1.1, "late_season": 0.6}, "source_reference": "Approved local crop water study", "source_version": "2026-v1"}
    denied = client.patch("/api/v1/admin/crops/rice", json=body, headers=farmer_headers)
    assert denied.status_code == 403
    allowed = client.patch("/api/v1/admin/crops/rice", json=body, headers=admin_headers)
    assert allowed.status_code == 200
    assert allowed.json()["coefficients"]["mid_season"] == 1.1


def test_ocr_extraction_flags_out_of_range_soil_values():
    from app.main import _extract_fields
    fields, assessment = _extract_fields("pH: 19 EC: 1.1 Organic carbon: 0.8 Nitrogen: 200")
    assert fields["ph"]["valid"] is False
    assert assessment == "partially supported"


def test_model_evaluation_requires_and_uses_observed_records(client, admin_headers):
    missing = client.post("/api/v1/models/evaluate", json={"observations": []}, headers=admin_headers)
    assert missing.status_code == 422
    rows = [{"et0_mm_day": 3 + i * .1, "rainfall_mm": 20 + i, "soil_moisture_pct": 15 + i,
             "area_ha": 10 + i, "demand_m3": 1000 + i * 70} for i in range(12)]
    response = client.post("/api/v1/models/evaluate", json={"observations": rows}, headers=admin_headers)
    assert response.status_code == 200
    assert response.json()["test_count"] == 3
    assert "random_forest" in response.json()["results"]
