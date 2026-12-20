"""Pydantic v2 domain models and fail-closed validation schemas for OrbitalPath Explorer."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CentralBodyId = Literal["earth", "sun", "mars", "moon"]
EnginePresetId = Literal["rp1_lox", "lh2_lox", "hypergolic", "ion", "custom"]
EvidenceMode = Literal["ucas", "sop"]
Verdict = Literal["GO", "NO-GO"]
TransferDirection = Literal["raising", "lowering"]


class SimulationRequest(BaseModel):
    """Input specification for a two-body Hohmann transfer and fuel budget run."""

    model_config = ConfigDict(extra="forbid")

    body_id: CentralBodyId = "earth"
    h1_km: float = Field(
        ...,
        description="Initial circular orbit altitude above central body surface (km).",
    )
    h2_km: float = Field(
        ...,
        description="Target circular orbit altitude above central body surface (km).",
    )
    dry_mass_kg: float = Field(
        ...,
        description="Spacecraft dry mass excluding propellant (kg).",
    )
    propellant_mass_kg: float | None = Field(
        default=None,
        description="Loaded usable propellant mass (kg). Required unless wet_mass_kg is given.",
    )
    wet_mass_kg: float | None = Field(
        default=None,
        description="Optional total initial wet mass m0 = m_dry + m_prop (kg).",
    )
    isp_s: float = Field(
        ...,
        description="Engine specific impulse I_sp (seconds).",
    )
    reserve_margin_pct: float = Field(
        default=5.0,
        ge=0.0,
        le=100.0,
        description="Mission delta-v reserve margin applied before propellant sizing (%).",
    )
    engine_name: str = Field(default="Custom", min_length=1, max_length=80)
    preset_id: str | None = Field(default=None, max_length=64)

    @field_validator("h1_km", "h2_km", "dry_mass_kg", "propellant_mass_kg", "wet_mass_kg", "isp_s", "reserve_margin_pct")
    @classmethod
    def _reject_non_finite(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("Numeric inputs must be finite real numbers (no NaN or Infinity).")
        return value

    @model_validator(mode="after")
    def _validate_physics(self) -> SimulationRequest:
        if self.h1_km <= 0.0:
            raise ValueError(
                "Initial altitude h₁ must be strictly greater than 0 km above the central body surface "
                "(sub-surface or zero-altitude orbits intersect the body)."
            )
        if self.h2_km <= 0.0:
            raise ValueError(
                "Target altitude h₂ must be strictly greater than 0 km above the central body surface "
                "(sub-surface or zero-altitude orbits intersect the body)."
            )
        if abs(self.h1_km - self.h2_km) <= 1e-6:
            raise ValueError(
                "Initial and target altitudes are identical (h₁ = h₂); "
                "a Hohmann transfer requires two distinct orbital radii."
            )
        if self.dry_mass_kg <= 0.0:
            raise ValueError(
                "Spacecraft dry mass (m_dry) must be strictly positive (> 0 kg) "
                "because the mass ratio m₀/m_dry divides by m_dry in the Tsiolkovsky equation."
            )
        if self.isp_s <= 0.0 or self.isp_s > 50_000.0:
            raise ValueError(
                "Specific impulse (I_sp) must be between 0 (exclusive) and 50,000 s. "
                "Typical values range from ~311 s (RP-1/LOX) to ~3,000 s (ion thrusters)."
            )

        if self.propellant_mass_kg is None and self.wet_mass_kg is None:
            raise ValueError(
                "Provide either propellant_mass_kg (> 0 kg) or wet_mass_kg (> dry_mass_kg) "
                "to define the spacecraft propellant load."
            )

        if self.wet_mass_kg is not None:
            if self.wet_mass_kg <= self.dry_mass_kg:
                raise ValueError(
                    "Wet mass (m₀) must be strictly greater than dry mass (m_dry) so loaded propellant "
                    "is positive and ln(m₀/m_dry) > 0 in the Tsiolkovsky rocket equation."
                )
            inferred_prop = self.wet_mass_kg - self.dry_mass_kg
            if self.propellant_mass_kg is not None:
                if abs(inferred_prop - self.propellant_mass_kg) > 1e-3:
                    raise ValueError(
                        "Inconsistent mass inputs: wet_mass_kg must equal dry_mass_kg + propellant_mass_kg."
                    )
            else:
                self.propellant_mass_kg = inferred_prop

        assert self.propellant_mass_kg is not None
        if self.propellant_mass_kg <= 0.0:
            raise ValueError(
                "Loaded propellant mass must be strictly positive (> 0 kg) so initial wet mass exceeds "
                "dry mass (m₀ > m_dry), required for ln(m₀/m_dry) > 0 in the Tsiolkovsky rocket equation."
            )
        return self


class TrajectoryPoint(BaseModel):
    """Single sampled point along the Hohmann transfer ellipse."""

    time_fraction: float
    mean_anomaly_rad: float
    eccentric_anomaly_rad: float
    true_anomaly_rad: float
    radius_m: float
    radius_km: float
    x_norm: float
    y_norm: float
    speed_m_s: float
    speed_km_s: float


class MathStep(BaseModel):
    """One symbolic + substituted calculation step for the 'Show the Math' drawer."""

    step_id: str
    title: str
    formula: str
    substituted: str
    result: str
    function_name: str
    file_path: str
    curriculum_ids: list[str]


class SimulationResult(BaseModel):
    """Complete SI + display-unit result for a Hohmann transfer simulation."""

    body_id: CentralBodyId
    body_name: str
    body_radius_km: float
    mu_m3_s2: float
    transfer_direction: TransferDirection
    engine_name: str
    preset_id: str | None = None

    # Orbital geometry & kinematics (SI + display units)
    h1_km: float
    h2_km: float
    r1_m: float
    r2_m: float
    r1_km: float
    r2_km: float
    semi_major_axis_m: float
    semi_major_axis_km: float
    eccentricity: float

    v1_m_s: float
    vt1_m_s: float
    vt2_m_s: float
    v2_m_s: float
    v1_km_s: float
    vt1_km_s: float
    vt2_km_s: float
    v2_km_s: float

    delta_v1_m_s: float
    delta_v2_m_s: float
    delta_v_total_m_s: float
    delta_v1_signed_m_s: float
    delta_v2_signed_m_s: float
    delta_v_design_m_s: float
    delta_v1_km_s: float
    delta_v2_km_s: float
    delta_v_total_km_s: float
    delta_v_design_km_s: float

    transfer_time_s: float
    transfer_time_hours: float
    transfer_time_days: float

    # Propulsion & Tsiolkovsky budget
    exhaust_velocity_m_s: float
    initial_mass_kg: float
    dry_mass_kg: float
    propellant_mass_kg: float
    isp_s: float
    reserve_margin_pct: float
    required_propellant_nominal_kg: float
    required_propellant_kg: float
    propellant_remaining_after_nominal_kg: float
    available_delta_v_m_s: float
    available_delta_v_km_s: float
    delta_v_margin_m_s: float
    delta_v_margin_km_s: float
    fuel_margin_kg: float
    fuel_margin_pct: float
    verdict: Verdict
    verdict_reason: str
    engineering_notes: list[str]

    trajectory_points: list[TrajectoryPoint]
    math_trace: list[MathStep]


class TrialCreateRequest(BaseModel):
    """Payload to compute and persist a simulation trial snapshot."""

    model_config = ConfigDict(extra="forbid")

    simulation: SimulationRequest
    label: str | None = Field(default=None, max_length=120)


class TrialRecord(BaseModel):
    """Persisted simulation trial snapshot stored in SQLite."""

    id: str
    created_at: str
    label: str
    preset_id: str | None
    body_id: str
    engine_name: str
    request: SimulationRequest
    result: SimulationResult


class EvidenceSynthesizeRequest(BaseModel):
    """Guided reflection inputs for compiling logged trials into portfolio evidence."""

    model_config = ConfigDict(extra="forbid")

    trial_ids: list[str] = Field(..., min_length=1, max_length=3)
    mode: EvidenceMode = "ucas"
    hypothesis_tested: str = Field(..., min_length=5, max_length=800)
    key_tradeoff_observed: str = Field(..., min_length=5, max_length=800)
    alevel_concept_applied: str = Field(..., min_length=3, max_length=400)
    save: bool = True

    @field_validator("hypothesis_tested", "key_tradeoff_observed", "alevel_concept_applied")
    @classmethod
    def _strip_and_check_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reflection fields must contain meaningful text (at least 3 non-space characters).")
        return cleaned


class EvidenceExportRequest(EvidenceSynthesizeRequest):
    """Export request supporting Markdown or JSON download."""

    export_format: Literal["markdown", "json"] = "markdown"


class EvidenceSections(BaseModel):
    """Structured four-part portfolio evidence block."""

    context: str
    quantitative_experiment: str
    engineering_tradeoff: str
    syllabus_link: str


class EvidenceResponse(BaseModel):
    """Synthesized UCAS / SoP evidence artifact anchored to trial numbers."""

    id: str | None = None
    mode: EvidenceMode
    created_at: str
    trial_ids: list[str]
    sections: EvidenceSections
    markdown: str
    word_count: int
    char_count: int
    cliche_warnings: list[str]
    comparison_summary: list[dict[str, Any]]
