"""FastAPI integration tests using TestClient and an isolated temporary SQLite DB."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import create_app


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "api_test.db")
    return TestClient(app)


def test_index_and_health(client: TestClient) -> None:
    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "OrbitalPath Explorer" in r_index.text

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"


def test_presets_endpoint(client: TestClient) -> None:
    resp = client.get("/api/presets")
    assert resp.status_code == 200
    data = resp.json()
    assert "earth" in data["central_bodies"]
    assert "sun" in data["central_bodies"]
    assert len(data["engine_presets"]) == 4
    assert len(data["mission_presets"]) == 3
    assert data["constants"]["g0_m_s2"] == pytest.approx(9.80665)


def test_curriculum_filters(client: TestClient) -> None:
    all_resp = client.get("/api/curriculum?include_further_maths=true")
    assert all_resp.status_code == 200
    all_data = all_resp.json()
    assert all_data["count"] == 14

    no_fm = client.get("/api/curriculum?include_further_maths=false").json()
    assert no_fm["count"] == 10
    assert all(not c["is_further_maths"] for c in no_fm["items"])

    prop_resp = client.get("/api/curriculum?module=Propulsion").json()
    assert prop_resp["count"] >= 2
    assert all(c["university_module"] == "Propulsion" for c in prop_resp["items"])

    search_resp = client.get("/api/curriculum?search=Kepler").json()
    assert search_resp["count"] >= 2


def test_code_snippet_allowlist(client: TestClient) -> None:
    ok = client.get("/api/code-snippet/compute_vis_viva_velocity")
    assert ok.status_code == 200
    body = ok.json()
    assert body["file_path"] == "engine/astrodynamics.py"
    assert "def compute_vis_viva_velocity" in body["source"]
    assert body["start_line"] > 0

    save_ok = client.get("/api/code-snippet/save_trial")
    assert save_ok.status_code == 200
    assert save_ok.json()["file_path"] == "storage/trials.py"

    missing = client.get("/api/code-snippet/os_system_hack")
    assert missing.status_code == 404


def test_simulate_valid_and_invalid_payloads(client: TestClient) -> None:
    valid = client.post(
        "/api/simulate",
        json={
            "body_id": "earth",
            "h1_km": 200,
            "h2_km": 35786,
            "dry_mass_kg": 1000,
            "propellant_mass_kg": 2000,
            "isp_s": 450,
            "reserve_margin_pct": 5,
            "engine_name": "LH2 / LOX (Hydrolox)",
        },
    )
    assert valid.status_code == 200
    sim = valid.json()
    assert sim["delta_v_total_km_s"] == pytest.approx(3.93, rel=0.01)
    assert sim["transfer_time_hours"] == pytest.approx(5.25, rel=0.01)
    assert sim["verdict"] == "GO"

    invalid_cases = [
        {"h1_km": 0, "h2_km": 35786, "dry_mass_kg": 1000, "propellant_mass_kg": 2000, "isp_s": 450},
        {"h1_km": 200, "h2_km": 200, "dry_mass_kg": 1000, "propellant_mass_kg": 2000, "isp_s": 450},
        {"h1_km": 200, "h2_km": 35786, "dry_mass_kg": 0, "propellant_mass_kg": 2000, "isp_s": 450},
        {"h1_km": 200, "h2_km": 35786, "dry_mass_kg": 1000, "propellant_mass_kg": 0, "isp_s": 450},
        {"h1_km": 200, "h2_km": 35786, "dry_mass_kg": 1000, "wet_mass_kg": 900, "isp_s": 450},
        {"h1_km": 200, "h2_km": 35786, "dry_mass_kg": 1000, "propellant_mass_kg": 2000, "isp_s": -10},
    ]
    for payload in invalid_cases:
        resp = client.post("/api/simulate", json={"body_id": "earth", **payload})
        assert resp.status_code == 422, f"Expected 422 for {payload}, got {resp.status_code}"


def test_trial_and_evidence_full_lifecycle(client: TestClient) -> None:
    t1_resp = client.post(
        "/api/trials",
        json={
            "label": "LEO-GEO RP-1 Baseline",
            "simulation": {
                "body_id": "earth",
                "h1_km": 200,
                "h2_km": 35786,
                "dry_mass_kg": 1000,
                "propellant_mass_kg": 2000,
                "isp_s": 311,
                "reserve_margin_pct": 5,
                "engine_name": "RP-1 / LOX (Kerolox)",
            },
        },
    )
    assert t1_resp.status_code == 201
    t1 = t1_resp.json()
    assert t1["result"]["verdict"] == "NO-GO"

    t2_resp = client.post(
        "/api/trials",
        json={
            "label": "LEO-GEO LH2 Upgrade",
            "simulation": {
                "body_id": "earth",
                "h1_km": 200,
                "h2_km": 35786,
                "dry_mass_kg": 1000,
                "propellant_mass_kg": 2000,
                "isp_s": 450,
                "reserve_margin_pct": 5,
                "engine_name": "LH2 / LOX (Hydrolox)",
            },
        },
    )
    assert t2_resp.status_code == 201
    t2 = t2_resp.json()
    assert t2["result"]["verdict"] == "GO"

    listed = client.get("/api/trials").json()
    assert len(listed) == 2

    reflection = {
        "trial_ids": [t1["id"], t2["id"]],
        "hypothesis_tested": "Upgrading specific impulse from 311 s to 450 s closes the GEO fuel shortfall.",
        "key_tradeoff_observed": "Required propellant drops sharply while cryogenic storage volume rises.",
        "alevel_concept_applied": "A-Level Maths integration of Tsiolkovsky rocket equation",
    }

    ucas = client.post("/api/evidence/synthesize", json={**reflection, "mode": "ucas"})
    assert ucas.status_code == 200
    assert "3.935" in ucas.json()["markdown"]

    sop = client.post("/api/evidence/synthesize", json={**reflection, "mode": "sop"})
    assert sop.status_code == 200
    assert sop.json()["word_count"] > ucas.json()["word_count"]

    exp_md = client.post(
        "/api/evidence/export",
        json={**reflection, "mode": "ucas", "export_format": "markdown"},
    )
    assert exp_md.status_code == 200
    assert "text/markdown" in exp_md.headers["content-type"]
    assert "attachment;" in exp_md.headers["content-disposition"]
    assert "# OrbitalPath Explorer" in exp_md.text

    exp_json = client.post(
        "/api/evidence/export",
        json={**reflection, "mode": "sop", "export_format": "json"},
    )
    assert exp_json.status_code == 200
    assert "application/json" in exp_json.headers["content-type"]
    assert len(exp_json.json()["trials"]) == 2

    del_resp = client.delete(f"/api/trials/{t1['id']}")
    assert del_resp.status_code == 200
    assert len(client.get("/api/trials").json()) == 1


def test_static_pages_bundle() -> None:
    import json

    docs_dir = Path(__file__).resolve().parent.parent / "docs"
    assert (docs_dir / ".nojekyll").exists()
    html = (docs_dir / "index.html").read_text(encoding="utf-8")
    assert 'data-runtime="static"' in html
    assert "/static/" not in html
    assert "./api_client.js" in html

    bundle = json.loads((docs_dir / "static_bundle.json").read_text(encoding="utf-8"))
    assert len(bundle["curriculum"]) == 14
    assert len(bundle["code_snippets"]) == 10
    assert "def compute_vis_viva_velocity" in bundle["code_snippets"]["compute_vis_viva_velocity"]["source"]
    assert "def save_trial" in bundle["code_snippets"]["save_trial"]["source"]

