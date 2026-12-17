"""Integration tests: demo network validation, network API/RBAC/audit, and YAML importer dry-run & rollback."""

from __future__ import annotations

import csv
import json
import tempfile
from pathlib import Path

import pytest
import yaml
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.models.network import CanalNode, LegalConstraint, Reservoir
from app.models.operations import AuditLog
from app.models.regions import DataSource, Village
from app.network.demo_generator import seed_demo_network
from app.network.importer import import_network_from_yaml
from tests.conftest import create_test_farmer, create_test_official, login_farmer, login_official


@pytest.mark.asyncio
async def test_demo_network_generation_passes_validation_and_rbac_writes(test_app, test_settings) -> None:
    app, session_maker, db = test_app

    # Ensure >= 45 villages in district 510 so seeded demo network spans 40-80 real villages cleanly
    existing_v = (await db.execute(select(Village).where(Village.district_lgd_code == 510))).scalars().all()
    next_code = 589801
    for i in range(max(0, 48 - len(existing_v))):
        db.add(
            Village(
                lgd_code=next_code + i,
                mandal_lgd_code=5034,
                district_lgd_code=510,
                name_en=f"Krishna Delta Village {i + 1}",
                centroid_lon=80.85 + (i % 12) * 0.045,
                centroid_lat=16.05 + (i // 12) * 0.08,
                geometry_quality="polygon",
            )
        )
    await db.commit()

    # Seed deterministic demo network
    seed_res = await seed_demo_network(db, region_lgd=510, seed=42, village_count=48)
    assert seed_res.reservoirs == 2
    assert seed_res.river_gauges == 2
    assert seed_res.outlets >= 20
    assert 40 <= seed_res.villages_linked <= 80
    assert seed_res.transfer_links == 1
    assert seed_res.constraints >= 3
    assert seed_res.validation.is_valid is True
    assert seed_res.validation.summary["errors"] == 0

    _, sa_totp = await create_test_official(db, test_settings, email="netsa@qwater.ap", role_id="super_admin")
    _, wa_totp = await create_test_official(db, test_settings, email="netwa@qwater.ap", role_id="water_admin", district_scopes=[510])
    _, an_totp = await create_test_official(db, test_settings, email="netan@qwater.ap", role_id="analyst")
    _, au_totp = await create_test_official(db, test_settings, email="netau@qwater.ap", role_id="auditor")
    await create_test_farmer(db, test_settings, mobile="9666666666", village_lgd_code=589725, verification_status="verified")

    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://t") as c_sa,
        AsyncClient(transport=transport, base_url="http://t") as c_wa,
        AsyncClient(transport=transport, base_url="http://t") as c_an,
        AsyncClient(transport=transport, base_url="http://t") as c_au,
        AsyncClient(transport=transport, base_url="http://t") as c_f,
    ):
        h_sa = await login_official(c_sa, email="netsa@qwater.ap", totp_secret=sa_totp)
        h_wa = await login_official(c_wa, email="netwa@qwater.ap", totp_secret=wa_totp)
        h_an = await login_official(c_an, email="netan@qwater.ap", totp_secret=an_totp)
        await login_official(c_au, email="netau@qwater.ap", totp_secret=au_totp)
        await login_farmer(c_f, mobile="9666666666")

        # Analyst reads graph, paths, validation, head-tail
        g_res = await c_an.get("/api/v1/network/graph", params={"district_lgd": 510})
        assert g_res.status_code == 200
        graph_json = g_res.json()
        assert graph_json["has_demo_data"] is True
        assert len(graph_json["reservoirs"]) == 2
        assert len(graph_json["outlets"]) >= 20

        val_res = await c_an.get("/api/v1/network/validation")
        assert val_res.status_code == 200
        assert val_res.json()["is_valid"] is True

        ht_res = await c_an.get("/api/v1/network/head-tail-classification")
        assert ht_res.status_code == 200
        counts = ht_res.json()["counts_by_reach"]
        assert counts["head"] > 0 and counts["middle"] > 0 and counts["tail"] > 0

        paths_res = await c_an.get(
            "/api/v1/network/paths",
            params={"from": "N-RES-GDV-02", "to": "N-VIL-589725"},
        )
        assert paths_res.status_code == 200
        assert len(paths_res.json()["paths"]) >= 1

        # Farmer gets simplified source summary for OWN village (589725), gets 403 on other village or global endpoints
        f_own = await c_f.get("/api/v1/network/villages/589725/sources")
        assert f_own.status_code == 200
        assert "Your water comes from" in f_own.json()["summary_text"]
        assert (await c_f.get("/api/v1/network/villages/590200/sources")).status_code == 403
        assert (await c_f.get("/api/v1/network/graph")).status_code == 403
        assert (await c_f.get("/api/v1/network/validation")).status_code == 403

        # Analyst & Auditor are READ-ONLY -> 403 on writes
        edge_id = graph_json["edges"][0]["id"]
        assert (
            await c_an.patch(f"/api/v1/network/edges/{edge_id}", json={"loss_coefficient": 0.08}, headers=h_an)
        ).status_code == 403
        assert (
            await c_an.post(
                "/api/v1/network/constraints",
                json={
                    "code": "X-DENY",
                    "title": "Blocked Analyst Write",
                    "constraint_type": "environmental_flow",
                    "applies_to_type": "basin",
                    "applies_to_id": "KRISHNA",
                    "limit_value": 10.0,
                    "unit": "m3/s",
                    "source_document": "Test",
                },
                headers=h_an,
            )
        ).status_code == 403

        # water_admin & super_admin CAN edit edge & constraints with before/after audit diff
        patch_edge = await c_wa.patch(
            f"/api/v1/network/edges/{edge_id}",
            json={"loss_coefficient": 0.075, "lining_status": "partially_lined"},
            headers=h_wa,
        )
        assert patch_edge.status_code == 200
        assert patch_edge.json()["loss_coefficient"] == 0.075

        add_con = await c_sa.post(
            "/api/v1/network/constraints",
            json={
                "code": "KWDT-RESERVE-TEST",
                "title": "KWDT Environmental Release Floor",
                "constraint_type": "tribunal_award",
                "applies_to_type": "basin",
                "applies_to_id": "KRISHNA",
                "limit_value": 5.0,
                "unit": "tmc",
                "period": "annual",
                "source_document": "KWDT-II Clause 7",
            },
            headers=h_sa,
        )
        assert add_con.status_code == 201
        con_id = add_con.json()["id"]
        # 5 TMC normalized to SI m3 (~141,584,232.96)
        assert add_con.json()["limit_value_si"] > 140_000_000.0

        # Confirm before/after audit log written
        async with session_maker() as verify_db:
            logs = (
                await verify_db.execute(
                    select(AuditLog).where(AuditLog.action == "network.edge_updated")
                )
            ).scalars().all()
            assert len(logs) == 1
            assert logs[0].details_json and "before" in logs[0].details_json and "after" in logs[0].details_json

        # Delete constraint cleanup check
        assert (await c_sa.delete(f"/api/v1/network/constraints/{con_id}", headers=h_sa)).status_code == 200


@pytest.mark.asyncio
async def test_yaml_network_importer_dry_run_and_validation_rollback(test_app) -> None:
    _app, session_maker, _db = test_app

    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        res_geojson = d / "reservoirs.geojson"
        nodes_csv = d / "nodes.csv"
        edges_csv = d / "edges.csv"
        cfg_yaml = d / "network_import.yaml"

        res_geojson.write_text(
            json.dumps(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {"RES_CODE": "REAL-RES-01", "RES_NAME": "Nagarjuna Sagar Real", "LIVE_TMC": 312.0, "DEAD_TMC": 96.0},
                            "geometry": {"type": "Point", "coordinates": [79.31, 16.57]},
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        with nodes_csv.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["CODE", "NAME", "TYPE", "VILLAGE_LGD", "DIST_LGD", "LON", "LAT"])
            w.writerow(["RN-RES", "Nagarjuna Sagar Head", "reservoir", "", "510", "79.31", "16.57"])
            w.writerow(["RN-V1", "Real Manginapudi", "village_demand_point", "589725", "510", "81.21", "16.23"])

        with edges_csv.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["ECODE", "FROM", "TO", "CAP_CUSECS", "LOSS", "LINING"])
            w.writerow(["RE-01", "RN-RES", "RN-V1", "3531.47", "0.06", "lined"])

        cfg_yaml.write_text(
            yaml.safe_dump(
                {
                    "source": {
                        "name": "APWRD Verified Registry Test",
                        "provider": "AP Irrigation Dept",
                        "license": "Open Govt Data",
                        "source_quality": "verified",
                    },
                    "reservoirs": {
                        "file": "reservoirs.geojson",
                        "volume_unit": "tmc",
                        "columns": {"code": "RES_CODE", "name_en": "RES_NAME", "live_capacity": "LIVE_TMC", "dead_storage": "DEAD_TMC"},
                    },
                    "nodes": {
                        "file": "nodes.csv",
                        "columns": {
                            "node_code": "CODE",
                            "name_en": "NAME",
                            "node_type": "TYPE",
                            "village_lgd_code": "VILLAGE_LGD",
                            "district_lgd_code": "DIST_LGD",
                            "lon": "LON",
                            "lat": "LAT",
                        },
                    },
                    "edges": {
                        "file": "edges.csv",
                        "flow_unit": "cusecs",
                        "columns": {
                            "edge_code": "ECODE",
                            "from_node_code": "FROM",
                            "to_node_code": "TO",
                            "capacity": "CAP_CUSECS",
                            "loss_coefficient": "LOSS",
                            "lining_status": "LINING",
                        },
                    },
                }
            ),
            encoding="utf-8",
        )

        # 1. Dry-run computes diffs + validation, rolls back completely
        async with session_maker() as db:
            dry_rep = await import_network_from_yaml(db, config_path=cfg_yaml, dry_run=True)
            assert dry_rep.dry_run is True
            assert dry_rep.rolled_back is True
            assert dry_rep.validation and dry_rep.validation.is_valid is True
            assert sum(s.inserted for s in dry_rep.diffs) == 4  # 1 res + 2 nodes + 1 edge
            assert (await db.execute(select(Reservoir).where(Reservoir.code == "REAL-RES-01"))).scalar_one_or_none() is None

        # 2. Live commit succeeds and writes provenance in data_sources
        async with session_maker() as db:
            live_rep = await import_network_from_yaml(db, config_path=cfg_yaml, dry_run=False)
            assert live_rep.committed is True
            assert live_rep.validation and live_rep.validation.is_valid is True
            res_row = (await db.execute(select(Reservoir).where(Reservoir.code == "REAL-RES-01"))).scalar_one_or_none()
            assert res_row is not None and res_row.is_demo is False
            src_row = (await db.execute(select(DataSource).where(DataSource.name == "APWRD Verified Registry Test"))).scalar_one_or_none()
            assert src_row is not None and src_row.checksum_sha256 == live_rep.checksum_sha256

        # 3. Broken edge CSV (missing capacity) triggers automatic rollback leaving DB clean of broken nodes
        with nodes_csv.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["CODE", "NAME", "TYPE", "VILLAGE_LGD", "DIST_LGD", "LON", "LAT"])
            w.writerow(["RN-BROKEN", "Broken Isolated Village", "village_demand_point", "589725", "510", "81.21", "16.23"])
        with edges_csv.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["ECODE", "FROM", "TO", "CAP_CUSECS", "LOSS", "LINING"])

        async with session_maker() as db:
            bad_rep = await import_network_from_yaml(db, config_path=cfg_yaml, dry_run=False, rollback_on_validation_error=True)
            assert bad_rep.committed is False
            assert bad_rep.rolled_back is True
            assert bad_rep.validation and bad_rep.validation.is_valid is False
            assert (await db.execute(select(CanalNode).where(CanalNode.node_code == "RN-BROKEN"))).scalar_one_or_none() is None
