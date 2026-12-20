"""Physics benchmark, Kepler solver, and fail-closed validation tests."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from engine.astrodynamics import (
    AU_M,
    CENTRAL_BODIES,
    G0_M_S2,
    compute_tsiolkovsky_budget,
    run_mission_simulation,
    solve_kepler_eccentric_anomaly,
)
from engine.models import SimulationRequest


class TestBenchmarkMissions:
    """Verify two-body Hohmann outputs against published reference values (1% tolerance)."""

    def test_earth_leo_to_geo_benchmark(self) -> None:
        req = SimulationRequest(
            body_id="earth",
            h1_km=200.0,
            h2_km=35_786.0,
            dry_mass_kg=1000.0,
            propellant_mass_kg=2000.0,
            isp_s=450.0,
            reserve_margin_pct=5.0,
            engine_name="LH2 / LOX (Hydrolox)",
            preset_id="earth_leo_to_geo",
        )
        res = run_mission_simulation(req)

        assert res.delta_v_total_km_s == pytest.approx(3.93, rel=0.01)
        assert res.transfer_time_hours == pytest.approx(5.25, rel=0.01)
        assert res.delta_v1_km_s == pytest.approx(2.457, rel=0.01)
        assert res.delta_v2_km_s == pytest.approx(1.478, rel=0.01)
        assert res.transfer_direction == "raising"
        assert res.verdict == "GO"
        assert len(res.trajectory_points) == 120
        assert len(res.math_trace) == 9

    def test_earth_leo_to_meo_benchmark(self) -> None:
        req = SimulationRequest(
            body_id="earth",
            h1_km=200.0,
            h2_km=20_200.0,
            dry_mass_kg=1200.0,
            propellant_mass_kg=2400.0,
            isp_s=320.0,
            reserve_margin_pct=5.0,
            engine_name="Hypergolic (MMH/N2O4)",
            preset_id="earth_leo_to_meo",
        )
        res = run_mission_simulation(req)

        assert res.delta_v_total_km_s == pytest.approx(3.508, rel=0.01)
        assert res.transfer_time_hours == pytest.approx(2.949, rel=0.01)
        assert res.verdict == "NO-GO"
        assert res.fuel_margin_kg < 0.0

    def test_sun_earth_to_mars_benchmark(self) -> None:
        r_sun = CENTRAL_BODIES["sun"].radius_m
        req = SimulationRequest(
            body_id="sun",
            h1_km=(AU_M - r_sun) / 1000.0,
            h2_km=(1.523679 * AU_M - r_sun) / 1000.0,
            dry_mass_kg=1500.0,
            propellant_mass_kg=4800.0,
            isp_s=450.0,
            reserve_margin_pct=5.0,
            engine_name="LH2 / LOX (Hydrolox)",
            preset_id="sun_earth_to_mars",
        )
        res = run_mission_simulation(req)

        assert res.delta_v_total_km_s == pytest.approx(5.594, rel=0.01)
        assert res.transfer_time_days == pytest.approx(258.9, rel=0.01)
        assert res.verdict == "GO"
        assert any("Patched-conics" in note for note in res.engineering_notes)

    def test_lowering_transfer_symmetry(self) -> None:
        up = run_mission_simulation(
            SimulationRequest(
                body_id="earth",
                h1_km=200.0,
                h2_km=35_786.0,
                dry_mass_kg=1000.0,
                propellant_mass_kg=2000.0,
                isp_s=450.0,
                reserve_margin_pct=5.0,
            )
        )
        down = run_mission_simulation(
            SimulationRequest(
                body_id="earth",
                h1_km=35_786.0,
                h2_km=200.0,
                dry_mass_kg=1000.0,
                propellant_mass_kg=2000.0,
                isp_s=450.0,
                reserve_margin_pct=5.0,
            )
        )
        assert down.transfer_direction == "lowering"
        assert down.delta_v_total_m_s == pytest.approx(up.delta_v_total_m_s, rel=1e-9)
        assert down.transfer_time_s == pytest.approx(up.transfer_time_s, rel=1e-9)
        assert down.delta_v1_signed_m_s < 0.0
        assert down.delta_v2_signed_m_s < 0.0


class TestTsiolkovskyAndVerdicts:
    """Verify propulsion sizing, GO/NO-GO flip, and exact boundary behavior."""

    def test_rp1_vs_lh2_leo_geo_verdict_flip(self) -> None:
        rp1 = run_mission_simulation(
            SimulationRequest(
                body_id="earth",
                h1_km=200.0,
                h2_km=35_786.0,
                dry_mass_kg=1000.0,
                propellant_mass_kg=2000.0,
                isp_s=311.0,
                reserve_margin_pct=5.0,
                engine_name="RP-1 / LOX",
            )
        )
        lh2 = run_mission_simulation(
            SimulationRequest(
                body_id="earth",
                h1_km=200.0,
                h2_km=35_786.0,
                dry_mass_kg=1000.0,
                propellant_mass_kg=2000.0,
                isp_s=450.0,
                reserve_margin_pct=5.0,
                engine_name="LH2 / LOX",
            )
        )
        assert rp1.verdict == "NO-GO"
        assert lh2.verdict == "GO"
        assert lh2.required_propellant_kg < rp1.required_propellant_kg

    def test_exact_boundary_is_go(self) -> None:
        delta_v_nom = 4000.0
        dry_mass = 1000.0
        isp = 450.0
        reserve_pct = 5.0
        dv_design = delta_v_nom * (1.0 + reserve_pct / 100.0)
        ve = isp * G0_M_S2
        exact_prop = dry_mass * (math.exp(dv_design / ve) - 1.0)

        budget = compute_tsiolkovsky_budget(
            delta_v_nominal_m_s=delta_v_nom,
            dry_mass_kg=dry_mass,
            propellant_mass_kg=exact_prop,
            isp_s=isp,
            reserve_margin_pct=reserve_pct,
        )
        assert budget.verdict == "GO"
        assert budget.fuel_margin_kg == pytest.approx(0.0, abs=1e-6)

    def test_ion_low_thrust_note(self) -> None:
        res = run_mission_simulation(
            SimulationRequest(
                body_id="earth",
                h1_km=200.0,
                h2_km=35_786.0,
                dry_mass_kg=1000.0,
                propellant_mass_kg=500.0,
                isp_s=3000.0,
                reserve_margin_pct=5.0,
                engine_name="Ion / Hall-Effect",
            )
        )
        assert res.verdict == "GO"
        assert any("Low-thrust note" in note for note in res.engineering_notes)


class TestKeplerSolver:
    """Verify Newton-Raphson Kepler solver convergence across eccentricities."""

    @pytest.mark.parametrize("ecc", [0.0, 0.2, 0.73, 0.95])
    @pytest.mark.parametrize("mean_anom", [0.0, math.pi / 4.0, math.pi / 2.0, math.pi])
    def test_kepler_residual(self, ecc: float, mean_anom: float) -> None:
        ecc_anom = solve_kepler_eccentric_anomaly(mean_anom, ecc)
        residual = abs(ecc_anom - ecc * math.sin(ecc_anom) - mean_anom)
        assert residual < 1e-9


class TestFailClosedValidation:
    """Ensure non-physical inputs are rejected with educational errors."""

    @pytest.mark.parametrize(
        "overrides",
        [
            {"h1_km": 0.0},
            {"h1_km": -100.0},
            {"h2_km": 0.0},
            {"h2_km": -50.0},
            {"h1_km": 400.0, "h2_km": 400.0},
            {"dry_mass_kg": 0.0},
            {"dry_mass_kg": -500.0},
            {"propellant_mass_kg": 0.0},
            {"propellant_mass_kg": -100.0},
            {"propellant_mass_kg": None, "wet_mass_kg": 1000.0},
            {"propellant_mass_kg": None, "wet_mass_kg": 900.0},
            {"isp_s": 0.0},
            {"isp_s": -300.0},
            {"reserve_margin_pct": -5.0},
            {"h1_km": float("nan")},
            {"isp_s": float("inf")},
        ],
    )
    def test_invalid_simulation_requests_rejected(self, overrides: dict) -> None:
        base = {
            "body_id": "earth",
            "h1_km": 200.0,
            "h2_km": 35_786.0,
            "dry_mass_kg": 1000.0,
            "propellant_mass_kg": 2000.0,
            "isp_s": 450.0,
            "reserve_margin_pct": 5.0,
        }
        base.update(overrides)
        with pytest.raises(ValidationError):
            SimulationRequest(**base)

    def test_wet_mass_alias_supported(self) -> None:
        req = SimulationRequest(
            body_id="earth",
            h1_km=200.0,
            h2_km=35_786.0,
            dry_mass_kg=1000.0,
            wet_mass_kg=3000.0,
            isp_s=450.0,
            reserve_margin_pct=5.0,
        )
        assert req.propellant_mass_kg == pytest.approx(2000.0)

    def test_extreme_dv_over_ve_rejected(self) -> None:
        with pytest.raises(ValueError, match="single-stage physical limits"):
            compute_tsiolkovsky_budget(
                delta_v_nominal_m_s=100_000.0,
                dry_mass_kg=1000.0,
                propellant_mass_kg=5000.0,
                isp_s=10.0,
                reserve_margin_pct=5.0,
            )
