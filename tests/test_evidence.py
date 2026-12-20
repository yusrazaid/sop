"""Unit tests for SQLite TrialStore and deterministic offline Evidence Synthesizer."""

from __future__ import annotations

from pathlib import Path

from engine.astrodynamics import run_mission_simulation
from engine.evidence import FORBIDDEN_CLICHES, synthesize_evidence
from engine.models import EvidenceSynthesizeRequest, SimulationRequest
from storage.trials import TrialStore


def _make_trial(store: TrialStore, label: str, isp_s: float, engine_name: str):
    req = SimulationRequest(
        body_id="earth",
        h1_km=200.0,
        h2_km=35_786.0,
        dry_mass_kg=1000.0,
        propellant_mass_kg=2000.0,
        isp_s=isp_s,
        reserve_margin_pct=5.0,
        engine_name=engine_name,
        preset_id="earth_leo_to_geo",
    )
    res = run_mission_simulation(req)
    return store.save_trial(label=label, request=req, result=res)


def test_trial_store_roundtrip(tmp_path: Path) -> None:
    db_file = tmp_path / "test_orbitalpath.db"
    store = TrialStore(db_path=db_file)

    t1 = _make_trial(store, "Baseline RP-1", 311.0, "RP-1 / LOX")
    t2 = _make_trial(store, "Upgrade LH2", 450.0, "LH2 / LOX")

    listed = store.list_trials()
    assert len(listed) == 2
    assert store.get_trial(t1.id) is not None

    ordered = store.get_trials_by_ids([t1.id, t2.id])
    assert [t.id for t in ordered] == [t1.id, t2.id]
    assert ordered[0].result.verdict == "NO-GO"
    assert ordered[1].result.verdict == "GO"

    assert store.delete_trial(t1.id) is True
    assert store.delete_trial(t1.id) is False
    assert len(store.list_trials()) == 1


def test_evidence_synthesizer_multi_trial_modes_and_no_cliches(tmp_path: Path) -> None:
    store = TrialStore(db_path=tmp_path / "ev.db")
    t1 = _make_trial(store, "Baseline RP-1", 311.0, "RP-1 / LOX")
    t2 = _make_trial(store, "Upgrade LH2", 450.0, "LH2 / LOX")

    ucas_req = EvidenceSynthesizeRequest(
        trial_ids=[t1.id, t2.id],
        mode="ucas",
        hypothesis_tested="Raising specific impulse above 400 s eliminates the LEO-to-GEO fuel shortfall.",
        key_tradeoff_observed="Higher I_sp cut required propellant mass dramatically at the cost of lower-density cryogenic storage.",
        alevel_concept_applied="A-Level Maths integration of the rocket equation and exponentials/logarithms",
    )
    sop_req = ucas_req.model_copy(update={"mode": "sop"})

    ucas_res = synthesize_evidence([t1, t2], ucas_req)
    sop_res = synthesize_evidence([t1, t2], sop_req)

    # Concrete numbers anchored in both modes
    for res in (ucas_res, sop_res):
        assert "3.935" in res.markdown
        assert "311" in res.markdown
        assert "450" in res.markdown
        assert "NO-GO" in res.markdown
        assert "GO" in res.markdown
        assert res.cliche_warnings == []
        lower_prose = " ".join(
            [
                res.sections.context,
                res.sections.quantitative_experiment,
                res.sections.engineering_tradeoff,
                res.sections.syllabus_link,
            ]
        ).lower()
        for cliche in FORBIDDEN_CLICHES:
            assert cliche not in lower_prose

    # SoP narrative is fuller than concise UCAS block
    assert sop_res.word_count > ucas_res.word_count

    # Persist reflection record
    ref_id = store.save_reflection(ucas_res, ucas_req)
    reflections = store.list_reflections()
    assert len(reflections) == 1
    assert reflections[0]["id"] == ref_id


def test_evidence_synthesizer_flags_student_cliche(tmp_path: Path) -> None:
    store = TrialStore(db_path=tmp_path / "cliche.db")
    t1 = _make_trial(store, "Single run", 450.0, "LH2 / LOX")
    req = EvidenceSynthesizeRequest(
        trial_ids=[t1.id],
        mode="ucas",
        hypothesis_tested="I am passionate about space and tested whether LH2 closes the margin.",
        key_tradeoff_observed="Reserve margins increased propellant requirements exponentially.",
        alevel_concept_applied="Physics gravitational fields and circular motion",
    )
    res = synthesize_evidence([t1], req)
    assert len(res.cliche_warnings) == 1
    assert "passionate about space" in res.cliche_warnings[0].lower()
