"""Deterministic offline Evidence Synthesizer for UCAS and Statement of Purpose portfolios.

Converts saved simulation snapshots and guided student reflections into structured
academic portfolio blocks anchored directly to quantitative outputs — without any
external LLM API keys or generic admissions clichés.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Protocol

from engine.models import (
    EvidenceResponse,
    EvidenceSections,
    EvidenceSynthesizeRequest,
    TrialRecord,
)

FORBIDDEN_CLICHES: tuple[str, ...] = (
    "passionate about space",
    "passionate about engineering",
    "since i was a child",
    "from a young age",
    "dreamed of",
    "always loved",
    "fascinated by the cosmos",
    "lifelong dream",
    "ever since i can remember",
    "broaden my horizons",
    "sparked my curiosity",
)


class OptionalLLMRefiner(Protocol):
    """Stubbed extension interface for optional future LLM polishing.

    OrbitalPath Explorer runs strictly offline by default via ``NoOpOfflineRefiner``.
    """

    def refine(self, sections: EvidenceSections, mode: str) -> EvidenceSections:
        """Return polished evidence sections (no-op in offline mode)."""


class NoOpOfflineRefiner:
    """Default deterministic offline refiner that preserves exact quantitative text."""

    def refine(self, sections: EvidenceSections, mode: str) -> EvidenceSections:
        return sections


def _detect_cliches(*texts: str) -> list[str]:
    joined = " ".join(texts).lower()
    warnings: list[str] = []
    for phrase in FORBIDDEN_CLICHES:
        if phrase in joined:
            warnings.append(
                f"Detected cliché phrase '{phrase}' in your reflection note. "
                "Consider replacing it with a specific physical quantity, hypothesis, or design constraint."
            )
    return warnings


def _format_transfer_time(hours: float, days: float) -> str:
    if days >= 2.0:
        return f"{days:.2f} days ({hours:,.1f} h)"
    return f"{hours:.2f} h"


def _ensure_period(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return stripped
    return stripped if stripped[-1] in ".!?" else f"{stripped}."


def _with_article(phrase: str) -> str:
    article = "an" if phrase[:1].lower() in {"a", "e", "i", "o", "u"} else "a"
    return f"{article} {phrase}"


def _build_comparison_summary(trials: list[TrialRecord]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for idx, t in enumerate(trials, start=1):
        r = t.result
        rows.append(
            {
                "index": idx,
                "id": t.id,
                "label": t.label,
                "body": r.body_name,
                "h1_km": round(r.h1_km, 1),
                "h2_km": round(r.h2_km, 1),
                "engine": r.engine_name,
                "isp_s": round(r.isp_s, 1),
                "delta_v_total_km_s": round(r.delta_v_total_km_s, 3),
                "delta_v_design_km_s": round(r.delta_v_design_km_s, 3),
                "available_delta_v_km_s": round(r.available_delta_v_km_s, 3),
                "transfer_time_hours": round(r.transfer_time_hours, 2),
                "transfer_time_days": round(r.transfer_time_days, 2),
                "dry_mass_kg": round(r.dry_mass_kg, 1),
                "propellant_mass_kg": round(r.propellant_mass_kg, 1),
                "required_propellant_kg": round(r.required_propellant_kg, 1),
                "fuel_margin_kg": round(r.fuel_margin_kg, 1),
                "fuel_margin_pct": round(r.fuel_margin_pct, 1),
                "verdict": r.verdict,
            }
        )
    return rows


def _build_markdown(
    mode: str,
    sections: EvidenceSections,
    trials: list[TrialRecord],
) -> str:
    mode_heading = (
        "UCAS Personal Statement Evidence Block"
        if mode == "ucas"
        else "Statement of Purpose Project Narrative"
    )
    lines = [
        f"# OrbitalPath Explorer — {mode_heading}",
        "",
        "## 1. Context",
        sections.context,
        "",
        "## 2. Quantitative Experiment",
        sections.quantitative_experiment,
        "",
        "## 3. Engineering Trade-off",
        sections.engineering_tradeoff,
        "",
        "## 4. Syllabus Link",
        sections.syllabus_link,
        "",
        "## Appendix: Logged Trial Telemetry",
        "",
        "| # | Trial | Body | Orbit (km) | Engine (I_sp) | Δv_tot (km/s) | t_H | m_req (kg) | Margin (kg / %) | Verdict |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for idx, t in enumerate(trials, start=1):
        r = t.result
        t_str = _format_transfer_time(r.transfer_time_hours, r.transfer_time_days)
        lines.append(
            f"| {idx} | {t.label} | {r.body_name} | {r.h1_km:,.0f}→{r.h2_km:,.0f} | "
            f"{r.engine_name} ({r.isp_s:g} s) | {r.delta_v_total_km_s:.3f} | {t_str} | "
            f"{r.required_propellant_kg:,.1f} | {r.fuel_margin_kg:+,.1f} ({r.fuel_margin_pct:+.1f}%) | "
            f"**{r.verdict}** |"
        )
    return "\n".join(lines).strip() + "\n"


def synthesize_evidence(
    trials: list[TrialRecord],
    request: EvidenceSynthesizeRequest,
    refiner: OptionalLLMRefiner | None = None,
) -> EvidenceResponse:
    """Deterministically compile 1–3 logged trials and student reflections into evidence prose."""
    if not trials:
        raise ValueError("At least one logged simulation trial is required to synthesize evidence.")

    active_refiner = refiner or NoOpOfflineRefiner()
    cliche_warnings = _detect_cliches(
        request.hypothesis_tested,
        request.key_tradeoff_observed,
        request.alevel_concept_applied,
    )

    first = trials[0].result
    last = trials[-1].result
    hypothesis = _ensure_period(request.hypothesis_tested)
    tradeoff = _ensure_period(request.key_tradeoff_observed)
    syllabus = _ensure_period(request.alevel_concept_applied)

    first_time = _format_transfer_time(first.transfer_time_hours, first.transfer_time_days)
    last_time = _format_transfer_time(last.transfer_time_hours, last.transfer_time_days)

    if len(trials) == 1:
        if request.mode == "ucas":
            context = (
                f"To verify theoretical two-body orbital mechanics in code, I built a Python "
                f"Hohmann transfer model and tested {_with_article(first.body_name)} transfer from "
                f"{first.h1_km:,.0f} km to {first.h2_km:,.0f} km altitude. Hypothesis: {hypothesis}"
            )
            quantitative = (
                f"Using vis-viva calculations in SI units, the mission required "
                f"Δv₁ = {first.delta_v1_km_s:.3f} km/s and Δv₂ = {first.delta_v2_km_s:.3f} km/s "
                f"(Δv_total = {first.delta_v_total_km_s:.3f} km/s; Δv_design = "
                f"{first.delta_v_design_km_s:.3f} km/s with {first.reserve_margin_pct:g}% reserve) "
                f"over t_H = {first_time}. With {first.engine_name} (I_sp = {first.isp_s:g} s, "
                f"m_dry = {first.dry_mass_kg:,.0f} kg, m_prop = {first.propellant_mass_kg:,.0f} kg), "
                f"the Tsiolkovsky equation yielded {first.required_propellant_kg:,.1f} kg required "
                f"propellant and a {first.fuel_margin_kg:+,.1f} kg ({first.fuel_margin_pct:+.1f}%) "
                f"margin ({first.verdict})."
            )
            engineering_tradeoff = (
                f"The key constraint was propellant efficiency relative to the {first.available_delta_v_km_s:.3f} km/s "
                f"available Δv budget. {tradeoff}"
            )
            syllabus_link = (
                f"This connected my A-Level study of {syllabus.rstrip('.')} directly to university-level "
                f"orbital mechanics, propulsion sizing, and test-verified numerical software."
            )
        else:
            context = (
                f"As an independent computational engineering investigation, I developed OrbitalPath Explorer "
                f"in Python (FastAPI, Pydantic v2, HTML5 Canvas) to evaluate coplanar two-impulse Hohmann "
                f"transfers under strict SI invariants. Focusing on {_with_article(first.body_name)} transfer from "
                f"{first.h1_km:,.0f} km to {first.h2_km:,.0f} km altitude, I framed a testable design hypothesis: "
                f"{hypothesis}"
            )
            quantitative = (
                f"The vis-viva energy integral produced circular speeds of {first.v1_km_s:.3f} km/s and "
                f"{first.v2_km_s:.3f} km/s with transfer-ellipse endpoints of {first.vt1_km_s:.3f} km/s and "
                f"{first.vt2_km_s:.3f} km/s, requiring impulsive burns of Δv₁ = {first.delta_v1_km_s:.3f} km/s "
                f"and Δv₂ = {first.delta_v2_km_s:.3f} km/s (Δv_total = {first.delta_v_total_km_s:.3f} km/s) "
                f"across a Keplerian transit of t_H = {first_time}. Applying a {first.reserve_margin_pct:g}% "
                f"reserve raised the design target to {first.delta_v_design_km_s:.3f} km/s. Evaluating "
                f"{first.engine_name} (I_sp = {first.isp_s:g} s, v_e = {first.exhaust_velocity_m_s:,.1f} m/s) "
                f"with {first.dry_mass_kg:,.0f} kg dry mass and {first.propellant_mass_kg:,.0f} kg loaded "
                f"propellant gave an available Δv of {first.available_delta_v_km_s:.3f} km/s versus "
                f"{first.required_propellant_kg:,.1f} kg required propellant, producing a "
                f"{first.fuel_margin_kg:+,.1f} kg ({first.fuel_margin_pct:+.1f}%) fuel margin and a "
                f"{first.verdict} launch-feasibility state."
            )
            engineering_tradeoff = (
                f"Inspecting the exponential sensitivity of the rocket equation exposed the primary system "
                f"trade-off. {tradeoff} Automated unit checks verified that boundary inputs and unit "
                f"conversions remained fail-closed throughout the simulation."
            )
            syllabus_link = (
                f"Through this build I bridged {syllabus.rstrip('.')} with core astronautical engineering "
                f"methods—specifically two-body dynamics, propulsion mass-fraction budgeting, and "
                f"reproducible state persistence—providing a quantitative foundation for degree-level "
                f"aerospace systems design."
            )
    else:
        dv_req_diff = last.required_propellant_kg - first.required_propellant_kg
        margin_diff = last.fuel_margin_kg - first.fuel_margin_kg
        isp_diff = last.isp_s - first.isp_s
        trial_count = len(trials)
        mid_note = ""
        if trial_count == 3:
            mid = trials[1].result
            mid_note = (
                f" An intermediate configuration ({mid.engine_name}, I_sp = {mid.isp_s:g} s, "
                f"Δv_total = {mid.delta_v_total_km_s:.3f} km/s) required {mid.required_propellant_kg:,.1f} kg "
                f"propellant and closed at {mid.fuel_margin_kg:+,.1f} kg ({mid.verdict})."
            )

        if request.mode == "ucas":
            context = (
                f"Using a Python Hohmann transfer simulator I built and unit-tested in SI units, "
                f"I ran {trial_count} controlled iterations on {_with_article(first.body_name)} mission "
                f"({first.h1_km:,.0f}→{first.h2_km:,.0f} km). Hypothesis: {hypothesis}"
            )
            quantitative = (
                f"Iteration 1 ({first.engine_name}, I_sp = {first.isp_s:g} s, "
                f"Δv_total = {first.delta_v_total_km_s:.3f} km/s, t_H = {first_time}) needed "
                f"{first.required_propellant_kg:,.1f} kg propellant against "
                f"{first.propellant_mass_kg:,.0f} kg loaded, ending {first.verdict} "
                f"({first.fuel_margin_kg:+,.1f} kg, {first.fuel_margin_pct:+.1f}%).{mid_note} "
                f"Iteration {trial_count} ({last.engine_name}, I_sp = {last.isp_s:g} s, "
                f"Δv_total = {last.delta_v_total_km_s:.3f} km/s, t_H = {last_time}) changed "
                f"required propellant by {dv_req_diff:+,.1f} kg to {last.required_propellant_kg:,.1f} kg, "
                f"shifting fuel margin by {margin_diff:+,.1f} kg to {last.fuel_margin_kg:+,.1f} kg "
                f"({last.fuel_margin_pct:+.1f}%, {last.verdict})."
            )
            engineering_tradeoff = (
                f"Comparing ΔI_sp = {isp_diff:+g} s highlighted the nonlinear mass penalty of "
                f"chemical propulsion: {tradeoff}"
            )
            syllabus_link = (
                f"Applying {syllabus.rstrip('.')} directly linked A-Level theory to quantitative "
                f"spacecraft propulsion trade studies and defensible GO/NO-GO engineering gating."
            )
        else:
            context = (
                f"To study how mission parameters drive launch feasibility rather than stopping at "
                f"textbook formulas, I engineered OrbitalPath Explorer and logged {trial_count} "
                f"reproducible simulation trials starting from {_with_article(first.body_name)} transfer between "
                f"{first.h1_km:,.0f} km and {first.h2_km:,.0f} km altitude. Each trial persisted "
                f"complete SI kinematics, propellant assumptions, and reserve margins in SQLite to "
                f"test a clear hypothesis: {hypothesis}"
            )
            quantitative = (
                f"In the baseline run (Trial 1: '{trials[0].label}'), the {first.engine_name} engine "
                f"(I_sp = {first.isp_s:g} s, v_e = {first.exhaust_velocity_m_s:,.1f} m/s) had to "
                f"deliver Δv_total = {first.delta_v_total_km_s:.3f} km/s "
                f"(Δv_design = {first.delta_v_design_km_s:.3f} km/s with {first.reserve_margin_pct:g}% "
                f"reserve) across a t_H = {first_time} transfer. With {first.dry_mass_kg:,.0f} kg dry "
                f"mass and {first.propellant_mass_kg:,.0f} kg loaded propellant, Tsiolkovsky sizing "
                f"demanded {first.required_propellant_kg:,.1f} kg, producing a fuel margin of "
                f"{first.fuel_margin_kg:+,.1f} kg ({first.fuel_margin_pct:+.1f}%) and a {first.verdict} "
                f"verdict.{mid_note} By Trial {trial_count} ('{trials[-1].label}', {last.engine_name}, "
                f"I_sp = {last.isp_s:g} s, Δv_total = {last.delta_v_total_km_s:.3f} km/s, "
                f"t_H = {last_time}), required propellant moved by {dv_req_diff:+,.1f} kg to "
                f"{last.required_propellant_kg:,.1f} kg while available Δv reached "
                f"{last.available_delta_v_km_s:.3f} km/s, moving the margin by {margin_diff:+,.1f} kg "
                f"to {last.fuel_margin_kg:+,.1f} kg ({last.fuel_margin_pct:+.1f}%) and terminating at "
                f"{last.verdict}."
            )
            engineering_tradeoff = (
                f"Across this {first.verdict} → {last.verdict} progression (ΔI_sp = {isp_diff:+g} s), "
                f"the exponential term exp(Δv / v_e) governed whether dry mass and propellant volume "
                f"remained practical. {tradeoff} Documenting exact deltas prevented qualitative guesswork "
                f"and mirrored real preliminary mission design reviews."
            )
            syllabus_link = (
                f"These iterations translated {syllabus.rstrip('.')} into working astrodynamics "
                f"software verified by automated pytest benchmarks. Combining analytical derivations "
                f"with fail-closed validation and reproducible experiment logs reflects the exact "
                f"quantitative discipline I aim to develop in a university Astronautical Engineering degree."
            )

    sections = active_refiner.refine(
        EvidenceSections(
            context=context,
            quantitative_experiment=quantitative,
            engineering_tradeoff=engineering_tradeoff,
            syllabus_link=syllabus_link,
        ),
        mode=request.mode,
    )

    prose_only = " ".join(
        [
            sections.context,
            sections.quantitative_experiment,
            sections.engineering_tradeoff,
            sections.syllabus_link,
        ]
    )
    markdown = _build_markdown(request.mode, sections, trials)

    return EvidenceResponse(
        id=f"ev_{uuid.uuid4().hex[:10]}",
        mode=request.mode,
        created_at=datetime.now(timezone.utc).isoformat(),
        trial_ids=[t.id for t in trials],
        sections=sections,
        markdown=markdown,
        word_count=len(prose_only.split()),
        char_count=len(prose_only),
        cliche_warnings=cliche_warnings,
        comparison_summary=_build_comparison_summary(trials),
    )
