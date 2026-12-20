"""FastAPI backend serving OrbitalPath Explorer APIs and static Mission Control UI."""

from __future__ import annotations

import inspect
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from engine import astrodynamics
from engine.evidence import synthesize_evidence
from engine.models import (
    EvidenceExportRequest,
    EvidenceResponse,
    EvidenceSynthesizeRequest,
    SimulationRequest,
    SimulationResult,
    TrialCreateRequest,
    TrialRecord,
)
from storage import trials as trials_module
from storage.trials import TrialStore

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
CURRICULUM_PATH = BASE_DIR / "data" / "curriculum.json"

CODE_SNIPPET_ALLOWLIST: dict[str, Callable[..., Any]] = {
    "compute_orbital_radius": astrodynamics.compute_orbital_radius,
    "compute_circular_velocity": astrodynamics.compute_circular_velocity,
    "compute_vis_viva_velocity": astrodynamics.compute_vis_viva_velocity,
    "compute_transfer_time": astrodynamics.compute_transfer_time,
    "compute_hohmann_transfer": astrodynamics.compute_hohmann_transfer,
    "compute_tsiolkovsky_budget": astrodynamics.compute_tsiolkovsky_budget,
    "solve_kepler_eccentric_anomaly": astrodynamics.solve_kepler_eccentric_anomaly,
    "sample_transfer_trajectory": astrodynamics.sample_transfer_trajectory,
    "run_mission_simulation": astrodynamics.run_mission_simulation,
    "save_trial": trials_module.save_trial,
}


def _load_curriculum() -> list[dict[str, Any]]:
    with CURRICULUM_PATH.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, list):
        raise RuntimeError("curriculum.json must contain a JSON array of cards.")
    return data


def create_app(db_path: Path | str | None = None) -> FastAPI:
    """Application factory enabling isolated temp SQLite stores during testing."""
    application = FastAPI(
        title="OrbitalPath Explorer",
        description="Interactive A-Level → Astronautical Engineering Hohmann transfer simulator & portfolio builder.",
        version="1.0.0",
    )
    application.state.trial_store = (
        TrialStore(db_path=db_path) if db_path is not None else TrialStore()
    )
    application.state.curriculum = _load_curriculum()

    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    def _get_store(request: Request) -> TrialStore:
        return request.app.state.trial_store

    @application.get("/", include_in_schema=False)
    def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @application.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "orbitalpath-explorer"}

    @application.get("/api/presets")
    def get_presets() -> dict[str, Any]:
        bodies = {
            body_id: {
                **asdict(body),
                "radius_km": body.radius_m / 1000.0,
            }
            for body_id, body in astrodynamics.CENTRAL_BODIES.items()
        }
        return {
            "central_bodies": bodies,
            "engine_presets": astrodynamics.ENGINE_PRESETS,
            "mission_presets": astrodynamics.MISSION_PRESETS,
            "constants": {
                "g0_m_s2": astrodynamics.G0_M_S2,
                "au_km": astrodynamics.AU_M / 1000.0,
                "earth_mu_m3_s2": astrodynamics.CENTRAL_BODIES["earth"].mu_m3_s2,
                "earth_radius_km": astrodynamics.CENTRAL_BODIES["earth"].radius_m / 1000.0,
            },
        }

    @application.get("/api/curriculum")
    def get_curriculum(
        request: Request,
        subject: str | None = Query(default=None),
        module: str | None = Query(default=None),
        include_further_maths: bool = Query(default=True),
        search: str = Query(default=""),
    ) -> dict[str, Any]:
        items: list[dict[str, Any]] = request.app.state.curriculum
        filtered: list[dict[str, Any]] = []
        q = search.strip().lower()

        for card in items:
            if not include_further_maths and card.get("is_further_maths"):
                continue
            if subject and subject.lower() != "all" and card["alevel_subject"].lower() != subject.lower():
                continue
            if module and module.lower() != "all" and card["university_module"].lower() != module.lower():
                continue
            if q:
                haystack = " ".join(
                    [
                        card.get("alevel_subject", ""),
                        card.get("alevel_topic", ""),
                        card.get("alevel_concept", ""),
                        card.get("university_module", ""),
                        card.get("university_detail", ""),
                        card.get("formula_display", ""),
                        card.get("code_target", {}).get("function", ""),
                    ]
                ).lower()
                if q not in haystack:
                    continue
            filtered.append(card)

        return {
            "total": len(items),
            "count": len(filtered),
            "include_further_maths": include_further_maths,
            "items": filtered,
        }

    @application.get("/api/code-snippet/{function_name}")
    def get_code_snippet(function_name: str) -> dict[str, Any]:
        fn = CODE_SNIPPET_ALLOWLIST.get(function_name)
        if fn is None:
            raise HTTPException(
                status_code=404,
                detail=f"Unknown or non-exposed code symbol '{function_name}'.",
            )
        source_file = Path(inspect.getsourcefile(fn) or "").resolve()
        try:
            rel_path = source_file.relative_to(BASE_DIR).as_posix()
        except ValueError:
            rel_path = source_file.name

        lines, start_line = inspect.getsourcelines(fn)
        end_line = start_line + len(lines) - 1
        return {
            "function_name": function_name,
            "file_path": rel_path,
            "start_line": start_line,
            "end_line": end_line,
            "docstring": inspect.getdoc(fn) or "",
            "source": "".join(lines),
        }

    @application.post("/api/simulate", response_model=SimulationResult)
    def simulate(payload: SimulationRequest) -> SimulationResult:
        try:
            return astrodynamics.run_mission_simulation(payload)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @application.get("/api/trials", response_model=list[TrialRecord])
    def list_trials(request: Request) -> list[TrialRecord]:
        return _get_store(request).list_trials()

    @application.post("/api/trials", response_model=TrialRecord, status_code=201)
    def create_trial(payload: TrialCreateRequest, request: Request) -> TrialRecord:
        try:
            result = astrodynamics.run_mission_simulation(payload.simulation)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        label = payload.label or ""
        return _get_store(request).save_trial(
            label=label,
            request=payload.simulation,
            result=result,
        )

    @application.delete("/api/trials/{trial_id}")
    def delete_trial(trial_id: str, request: Request) -> dict[str, Any]:
        deleted = _get_store(request).delete_trial(trial_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Trial '{trial_id}' not found.")
        return {"deleted": True, "id": trial_id}

    @application.post("/api/evidence/synthesize", response_model=EvidenceResponse)
    def evidence_synthesize(
        payload: EvidenceSynthesizeRequest,
        request: Request,
    ) -> EvidenceResponse:
        store = _get_store(request)
        unique_ids = list(dict.fromkeys(payload.trial_ids))
        trials = store.get_trials_by_ids(unique_ids)
        if len(trials) != len(unique_ids):
            found = {t.id for t in trials}
            missing = [tid for tid in unique_ids if tid not in found]
            raise HTTPException(
                status_code=404,
                detail=f"One or more trials could not be found: {', '.join(missing)}.",
            )
        response = synthesize_evidence(trials=trials, request=payload)
        if payload.save:
            store.save_reflection(response=response, request=payload)
        return response

    @application.post("/api/evidence/export")
    def evidence_export(payload: EvidenceExportRequest, request: Request) -> Response:
        store = _get_store(request)
        unique_ids = list(dict.fromkeys(payload.trial_ids))
        trials = store.get_trials_by_ids(unique_ids)
        if len(trials) != len(unique_ids):
            found = {t.id for t in trials}
            missing = [tid for tid in unique_ids if tid not in found]
            raise HTTPException(
                status_code=404,
                detail=f"One or more trials could not be found: {', '.join(missing)}.",
            )
        response = synthesize_evidence(trials=trials, request=payload)
        if payload.export_format == "json":
            filename = f"orbitalpath-evidence-{payload.mode}.json"
            return JSONResponse(
                content={
                    "evidence": response.model_dump(),
                    "reflection": {
                        "hypothesis_tested": payload.hypothesis_tested,
                        "key_tradeoff_observed": payload.key_tradeoff_observed,
                        "alevel_concept_applied": payload.alevel_concept_applied,
                    },
                    "trials": [
                        {
                            "id": t.id,
                            "label": t.label,
                            "created_at": t.created_at,
                            "request": t.request.model_dump(),
                            "result": t.result.model_dump(exclude={"trajectory_points", "math_trace"}),
                        }
                        for t in trials
                    ],
                },
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )

        filename = f"orbitalpath-evidence-{payload.mode}.md"
        return Response(
            content=response.markdown,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    return application


app = create_app()
