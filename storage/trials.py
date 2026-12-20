"""Thread-safe SQLite persistence for OrbitalPath Explorer trials and reflections."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from engine.models import (
    EvidenceResponse,
    EvidenceSynthesizeRequest,
    SimulationRequest,
    SimulationResult,
    TrialRecord,
)

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "orbitalpath.db"


class TrialStore:
    """SQLite-backed store managing saved simulation trials and evidence logs."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS trials (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    label TEXT NOT NULL,
                    preset_id TEXT,
                    body_id TEXT NOT NULL,
                    engine_name TEXT NOT NULL,
                    request_json TEXT NOT NULL,
                    result_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_trials_created_at
                    ON trials (created_at DESC);

                CREATE TABLE IF NOT EXISTS reflections (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    trial_ids_json TEXT NOT NULL,
                    hypothesis_tested TEXT NOT NULL,
                    key_tradeoff_observed TEXT NOT NULL,
                    alevel_concept_applied TEXT NOT NULL,
                    response_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_reflections_created_at
                    ON reflections (created_at DESC);
                """
            )

    @staticmethod
    def _row_to_trial(row: sqlite3.Row) -> TrialRecord:
        return TrialRecord(
            id=row["id"],
            created_at=row["created_at"],
            label=row["label"],
            preset_id=row["preset_id"],
            body_id=row["body_id"],
            engine_name=row["engine_name"],
            request=SimulationRequest.model_validate_json(row["request_json"]),
            result=SimulationResult.model_validate_json(row["result_json"]),
        )

    def save_trial(
        self,
        label: str,
        request: SimulationRequest,
        result: SimulationResult,
    ) -> TrialRecord:
        """Persist a validated simulation snapshot atomically and return the record."""
        trial_id = f"tr_{uuid.uuid4().hex[:10]}"
        created_at = datetime.now(timezone.utc).isoformat()
        clean_label = label.strip() if label and label.strip() else (
            f"{result.body_name} {request.h1_km:g}→{request.h2_km:g} km ({result.engine_name})"
        )

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO trials (
                    id, created_at, label, preset_id, body_id, engine_name, request_json, result_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    trial_id,
                    created_at,
                    clean_label,
                    request.preset_id,
                    request.body_id,
                    request.engine_name,
                    request.model_dump_json(),
                    result.model_dump_json(),
                ),
            )

        return TrialRecord(
            id=trial_id,
            created_at=created_at,
            label=clean_label,
            preset_id=request.preset_id,
            body_id=request.body_id,
            engine_name=request.engine_name,
            request=request,
            result=result,
        )

    def list_trials(self) -> list[TrialRecord]:
        """Return all saved trials ordered newest first."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM trials ORDER BY created_at DESC"
            ).fetchall()
        return [self._row_to_trial(r) for r in rows]

    def get_trial(self, trial_id: str) -> TrialRecord | None:
        """Fetch a single saved trial by ID, or None if not found."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM trials WHERE id = ?", (trial_id,)
            ).fetchone()
        return self._row_to_trial(row) if row else None

    def get_trials_by_ids(self, trial_ids: list[str]) -> list[TrialRecord]:
        """Fetch trials matching the given IDs while preserving the caller's order."""
        if not trial_ids:
            return []
        placeholders = ",".join("?" for _ in trial_ids)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM trials WHERE id IN ({placeholders})",
                tuple(trial_ids),
            ).fetchall()
        by_id = {row["id"]: self._row_to_trial(row) for row in rows}
        return [by_id[tid] for tid in trial_ids if tid in by_id]

    def delete_trial(self, trial_id: str) -> bool:
        """Delete a trial by ID; return True if a row was removed."""
        with self._lock, self._connect() as conn:
            cursor = conn.execute("DELETE FROM trials WHERE id = ?", (trial_id,))
        return cursor.rowcount > 0

    def save_reflection(
        self,
        response: EvidenceResponse,
        request: EvidenceSynthesizeRequest,
    ) -> str:
        """Persist a synthesized evidence artifact alongside the student's reflection."""
        reflection_id = response.id or f"ev_{uuid.uuid4().hex[:10]}"
        response.id = reflection_id
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO reflections (
                    id, created_at, mode, trial_ids_json,
                    hypothesis_tested, key_tradeoff_observed, alevel_concept_applied,
                    response_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    reflection_id,
                    response.created_at,
                    response.mode,
                    json.dumps(request.trial_ids),
                    request.hypothesis_tested,
                    request.key_tradeoff_observed,
                    request.alevel_concept_applied,
                    response.model_dump_json(),
                ),
            )
        return reflection_id

    def list_reflections(self) -> list[dict[str, Any]]:
        """Return saved reflections newest first."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM reflections ORDER BY created_at DESC"
            ).fetchall()
        return [
            {
                "id": row["id"],
                "created_at": row["created_at"],
                "mode": row["mode"],
                "trial_ids": json.loads(row["trial_ids_json"]),
                "hypothesis_tested": row["hypothesis_tested"],
                "key_tradeoff_observed": row["key_tradeoff_observed"],
                "alevel_concept_applied": row["alevel_concept_applied"],
                "response": json.loads(row["response_json"]),
            }
            for row in rows
        ]


def save_trial(
    store: TrialStore,
    label: str,
    request: SimulationRequest,
    result: SimulationResult,
) -> TrialRecord:
    """Module-level helper delegating to TrialStore.save_trial for curriculum deep-linking."""
    return store.save_trial(label=label, request=request, result=result)
