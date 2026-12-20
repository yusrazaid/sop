"""Pure SI two-body Hohmann transfer and Tsiolkovsky propulsion engine.

Every internal physics calculation operates strictly in SI units:
- Distance / radius: metres (m)
- Mass: kilograms (kg)
- Time: seconds (s)
- Velocity / delta-v: metres per second (m/s)
- Gravitational parameter (mu = G*M): m^3 / s^2

Conversion to display units (km, km/s, hours, days) happens only at the
boundary inside ``run_mission_simulation`` so an A-Level Physics or Computer
Science student can read, verify, and trace every equation directly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from engine.models import (
    CentralBodyId,
    MathStep,
    SimulationRequest,
    SimulationResult,
    TrajectoryPoint,
    TransferDirection,
    Verdict,
)

# Standard IAU / NASA SI constants
G0_M_S2: float = 9.80665
AU_M: float = 149_597_870_700.0
MAX_DV_OVER_VE: float = 500.0


@dataclass(frozen=True)
class CelestialBody:
    """Physical constants for a supported central attracting body."""

    body_id: CentralBodyId
    display_name: str
    mu_m3_s2: float
    radius_m: float
    color: str
    altitude_note: str


CENTRAL_BODIES: dict[CentralBodyId, CelestialBody] = {
    "earth": CelestialBody(
        body_id="earth",
        display_name="Earth",
        mu_m3_s2=3.986004418e14,
        radius_m=6_371_000.0,
        color="#38bdf8",
        altitude_note="Altitude measured above mean Earth radius (6,371 km).",
    ),
    "sun": CelestialBody(
        body_id="sun",
        display_name="Sun (Heliocentric)",
        mu_m3_s2=1.32712440018e20,
        radius_m=696_340_000.0,
        color="#fbbf24",
        altitude_note="Altitude measured above solar radius (696,340 km); 1 AU ≈ 148,901,531 km alt.",
    ),
    "mars": CelestialBody(
        body_id="mars",
        display_name="Mars",
        mu_m3_s2=4.282837e13,
        radius_m=3_389_500.0,
        color="#f97316",
        altitude_note="Altitude measured above mean Mars radius (3,389.5 km).",
    ),
    "moon": CelestialBody(
        body_id="moon",
        display_name="Moon",
        mu_m3_s2=4.9048695e12,
        radius_m=1_737_400.0,
        color="#cbd5e1",
        altitude_note="Altitude measured above mean lunar radius (1,737.4 km).",
    ),
}

ENGINE_PRESETS: list[dict[str, float | str]] = [
    {
        "id": "rp1_lox",
        "name": "RP-1 / LOX (Kerolox)",
        "short_label": "RP-1/LOX",
        "isp_s": 311.0,
        "description": "Dense hydrocarbon booster propellant; high thrust, moderate specific impulse.",
    },
    {
        "id": "lh2_lox",
        "name": "LH2 / LOX (Hydrolox)",
        "short_label": "LH2/LOX",
        "isp_s": 450.0,
        "description": "Cryogenic upper-stage propellant; high specific impulse, lower propellant density.",
    },
    {
        "id": "hypergolic",
        "name": "Hypergolic (MMH/N2O4)",
        "short_label": "Hypergolic",
        "isp_s": 320.0,
        "description": "Storable self-igniting bipropellant favored for deep-space apogee motors.",
    },
    {
        "id": "ion",
        "name": "Ion / Hall-Effect (Xenon)",
        "short_label": "Ion",
        "isp_s": 3000.0,
        "description": "Electric propulsion with extreme I_sp; low thrust means real transfers spiral slowly.",
    },
]

MISSION_PRESETS: list[dict[str, float | str]] = [
    {
        "id": "earth_leo_to_geo",
        "label": "Earth LEO → GEO",
        "subtitle": "200 km → 35,786 km (Geostationary Transfer)",
        "body_id": "earth",
        "h1_km": 200.0,
        "h2_km": 35_786.0,
        "dry_mass_kg": 1000.0,
        "propellant_mass_kg": 2000.0,
        "engine_preset_id": "lh2_lox",
        "engine_name": "LH2 / LOX (Hydrolox)",
        "isp_s": 450.0,
        "reserve_margin_pct": 5.0,
    },
    {
        "id": "earth_leo_to_meo",
        "label": "Earth LEO → MEO",
        "subtitle": "200 km → 20,200 km (GPS Constellation — NO-GO Challenge)",
        "body_id": "earth",
        "h1_km": 200.0,
        "h2_km": 20_200.0,
        "dry_mass_kg": 1200.0,
        "propellant_mass_kg": 2400.0,
        "engine_preset_id": "hypergolic",
        "engine_name": "Hypergolic (MMH/N2O4)",
        "isp_s": 320.0,
        "reserve_margin_pct": 5.0,
    },
    {
        "id": "sun_earth_to_mars",
        "label": "Earth → Mars (Heliocentric)",
        "subtitle": "1.000 AU → 1.524 AU (Interplanetary Transfer)",
        "body_id": "sun",
        "h1_km": round((AU_M - CENTRAL_BODIES["sun"].radius_m) / 1000.0, 1),
        "h2_km": round((1.523679 * AU_M - CENTRAL_BODIES["sun"].radius_m) / 1000.0, 1),
        "dry_mass_kg": 1500.0,
        "propellant_mass_kg": 4800.0,
        "engine_preset_id": "lh2_lox",
        "engine_name": "LH2 / LOX (Hydrolox)",
        "isp_s": 450.0,
        "reserve_margin_pct": 5.0,
    },
]


@dataclass(frozen=True)
class HohmannKinematics:
    """SI orbital mechanics results for a coplanar circular-to-circular Hohmann transfer."""

    r1_m: float
    r2_m: float
    semi_major_axis_m: float
    eccentricity: float
    v1_m_s: float
    vt1_m_s: float
    vt2_m_s: float
    v2_m_s: float
    delta_v1_m_s: float
    delta_v2_m_s: float
    delta_v1_signed_m_s: float
    delta_v2_signed_m_s: float
    delta_v_total_m_s: float
    transfer_time_s: float
    transfer_direction: TransferDirection


@dataclass(frozen=True)
class PropulsionBudget:
    """SI Tsiolkovsky rocket equation propellant sizing and GO/NO-GO margin."""

    exhaust_velocity_m_s: float
    initial_mass_kg: float
    dry_mass_kg: float
    propellant_mass_kg: float
    isp_s: float
    reserve_margin_pct: float
    delta_v_nominal_m_s: float
    delta_v_design_m_s: float
    available_delta_v_m_s: float
    delta_v_margin_m_s: float
    required_propellant_nominal_kg: float
    required_propellant_kg: float
    propellant_remaining_after_nominal_kg: float
    fuel_margin_kg: float
    fuel_margin_pct: float
    verdict: Verdict
    verdict_reason: str


def compute_orbital_radius(body_radius_m: float, altitude_m: float) -> float:
    """Return geocentric/heliocentric orbital radius r = R_body + h (metres)."""
    if body_radius_m <= 0.0:
        raise ValueError("Central body radius must be strictly positive (m).")
    if altitude_m <= 0.0:
        raise ValueError("Orbital altitude must be strictly positive (> 0 m).")
    return body_radius_m + altitude_m


def compute_circular_velocity(mu_m3_s2: float, radius_m: float) -> float:
    """Compute circular orbital speed v_c = sqrt(mu / r) from gravity = centripetal force."""
    if mu_m3_s2 <= 0.0 or radius_m <= 0.0:
        raise ValueError("Both gravitational parameter mu and orbital radius r must be positive.")
    return math.sqrt(mu_m3_s2 / radius_m)


def compute_vis_viva_velocity(
    mu_m3_s2: float,
    radius_m: float,
    semi_major_axis_m: float,
) -> float:
    """Compute instantaneous orbital speed using the vis-viva equation.

    Formula: v = sqrt(mu * (2/r - 1/a))
    Derived directly from conservation of specific orbital energy:
        v^2 / 2 - mu / r = -mu / (2a)
    """
    if mu_m3_s2 <= 0.0 or radius_m <= 0.0 or semi_major_axis_m <= 0.0:
        raise ValueError("mu, radius r, and semi-major axis a must all be strictly positive.")
    term = mu_m3_s2 * (2.0 / radius_m - 1.0 / semi_major_axis_m)
    if term < 0.0:
        raise ValueError("Unphysical elliptical orbit state: vis-viva term is negative.")
    return math.sqrt(term)


def compute_transfer_time(mu_m3_s2: float, semi_major_axis_m: float) -> float:
    """Return half the Keplerian orbital period t_H = pi * sqrt(a^3 / mu) (seconds)."""
    if mu_m3_s2 <= 0.0 or semi_major_axis_m <= 0.0:
        raise ValueError("mu and semi-major axis a must be strictly positive.")
    return math.pi * math.sqrt((semi_major_axis_m ** 3) / mu_m3_s2)


def compute_hohmann_transfer(
    body: CelestialBody,
    h1_m: float,
    h2_m: float,
) -> HohmannKinematics:
    """Compute exact two-impulse Hohmann transfer kinematics in SI units.

    Supports both orbit-raising (h2 > h1, two prograde burns) and
    orbit-lowering (h2 < h1, two retrograde burns).
    """
    if abs(h1_m - h2_m) <= 1e-3:
        raise ValueError("Initial and target altitudes must differ for a Hohmann transfer.")

    r1_m = compute_orbital_radius(body.radius_m, h1_m)
    r2_m = compute_orbital_radius(body.radius_m, h2_m)
    semi_major_axis_m = 0.5 * (r1_m + r2_m)
    eccentricity = abs(r2_m - r1_m) / (r1_m + r2_m)
    transfer_direction: TransferDirection = "raising" if r2_m > r1_m else "lowering"

    # Initial and target circular speeds
    v1_m_s = compute_circular_velocity(body.mu_m3_s2, r1_m)
    v2_m_s = compute_circular_velocity(body.mu_m3_s2, r2_m)

    # Transfer ellipse speeds at departure (r1) and arrival (r2)
    vt1_m_s = compute_vis_viva_velocity(body.mu_m3_s2, r1_m, semi_major_axis_m)
    vt2_m_s = compute_vis_viva_velocity(body.mu_m3_s2, r2_m, semi_major_axis_m)

    # Signed tangential impulses (positive = prograde, negative = retrograde)
    delta_v1_signed_m_s = vt1_m_s - v1_m_s
    delta_v2_signed_m_s = v2_m_s - vt2_m_s

    delta_v1_m_s = abs(delta_v1_signed_m_s)
    delta_v2_m_s = abs(delta_v2_signed_m_s)
    delta_v_total_m_s = delta_v1_m_s + delta_v2_m_s

    transfer_time_s = compute_transfer_time(body.mu_m3_s2, semi_major_axis_m)

    return HohmannKinematics(
        r1_m=r1_m,
        r2_m=r2_m,
        semi_major_axis_m=semi_major_axis_m,
        eccentricity=eccentricity,
        v1_m_s=v1_m_s,
        vt1_m_s=vt1_m_s,
        vt2_m_s=vt2_m_s,
        v2_m_s=v2_m_s,
        delta_v1_m_s=delta_v1_m_s,
        delta_v2_m_s=delta_v2_m_s,
        delta_v1_signed_m_s=delta_v1_signed_m_s,
        delta_v2_signed_m_s=delta_v2_signed_m_s,
        delta_v_total_m_s=delta_v_total_m_s,
        transfer_time_s=transfer_time_s,
        transfer_direction=transfer_direction,
    )


def compute_tsiolkovsky_budget(
    delta_v_nominal_m_s: float,
    dry_mass_kg: float,
    propellant_mass_kg: float,
    isp_s: float,
    reserve_margin_pct: float = 5.0,
) -> PropulsionBudget:
    """Evaluate fuel feasibility using the Tsiolkovsky rocket equation.

    Equations (SI):
        v_e = I_sp * g_0
        Delta_v_design = Delta_v_nominal * (1 + reserve_pct / 100)
        Delta_v_available = v_e * ln(m_0 / m_dry)
        m_prop_required = m_dry * (exp(Delta_v_design / v_e) - 1)
    """
    if delta_v_nominal_m_s <= 0.0:
        raise ValueError("Total nominal delta-v must be strictly positive.")
    if dry_mass_kg <= 0.0:
        raise ValueError("Spacecraft dry mass must be strictly positive (> 0 kg).")
    if propellant_mass_kg <= 0.0:
        raise ValueError("Loaded propellant mass must be strictly positive (> 0 kg).")
    if isp_s <= 0.0:
        raise ValueError("Specific impulse I_sp must be strictly positive (> 0 s).")
    if reserve_margin_pct < 0.0 or reserve_margin_pct > 100.0:
        raise ValueError("Reserve margin percentage must lie between 0% and 100%.")

    exhaust_velocity_m_s = isp_s * G0_M_S2
    delta_v_design_m_s = delta_v_nominal_m_s * (1.0 + reserve_margin_pct / 100.0)

    ratio_design = delta_v_design_m_s / exhaust_velocity_m_s
    if ratio_design > MAX_DV_OVER_VE:
        raise ValueError(
            f"Required Δv/v_e ratio ({ratio_design:.1f}) exceeds single-stage physical limits "
            f"(max {MAX_DV_OVER_VE:.0f}). Increase I_sp or use multi-stage staging."
        )

    initial_mass_kg = dry_mass_kg + propellant_mass_kg
    available_delta_v_m_s = exhaust_velocity_m_s * math.log(initial_mass_kg / dry_mass_kg)
    delta_v_margin_m_s = available_delta_v_m_s - delta_v_design_m_s

    required_propellant_nominal_kg = dry_mass_kg * (
        math.exp(delta_v_nominal_m_s / exhaust_velocity_m_s) - 1.0
    )
    required_propellant_kg = dry_mass_kg * (math.exp(ratio_design) - 1.0)
    propellant_remaining_after_nominal_kg = (
        initial_mass_kg * math.exp(-delta_v_nominal_m_s / exhaust_velocity_m_s) - dry_mass_kg
    )

    fuel_margin_kg = propellant_mass_kg - required_propellant_kg
    fuel_margin_pct = (fuel_margin_kg / required_propellant_kg) * 100.0

    # Small tolerance avoids flaky float rounding right on the exact analytical boundary
    is_go = delta_v_margin_m_s >= -1e-9
    verdict: Verdict = "GO" if is_go else "NO-GO"
    if is_go:
        verdict_reason = (
            f"Available Δv ({available_delta_v_m_s / 1000.0:.3f} km/s) meets or exceeds design Δv "
            f"({delta_v_design_m_s / 1000.0:.3f} km/s) including {reserve_margin_pct:g}% reserve, "
            f"leaving +{fuel_margin_kg:,.1f} kg ({fuel_margin_pct:+.1f}%) fuel margin."
        )
    else:
        shortfall_kg = abs(fuel_margin_kg)
        verdict_reason = (
            f"Propellant shortfall of {shortfall_kg:,.1f} kg ({fuel_margin_pct:.1f}%): available Δv "
            f"({available_delta_v_m_s / 1000.0:.3f} km/s) is below design Δv "
            f"({delta_v_design_m_s / 1000.0:.3f} km/s). Increase I_sp, load more propellant, "
            "or reduce dry mass."
        )

    return PropulsionBudget(
        exhaust_velocity_m_s=exhaust_velocity_m_s,
        initial_mass_kg=initial_mass_kg,
        dry_mass_kg=dry_mass_kg,
        propellant_mass_kg=propellant_mass_kg,
        isp_s=isp_s,
        reserve_margin_pct=reserve_margin_pct,
        delta_v_nominal_m_s=delta_v_nominal_m_s,
        delta_v_design_m_s=delta_v_design_m_s,
        available_delta_v_m_s=available_delta_v_m_s,
        delta_v_margin_m_s=delta_v_margin_m_s,
        required_propellant_nominal_kg=required_propellant_nominal_kg,
        required_propellant_kg=required_propellant_kg,
        propellant_remaining_after_nominal_kg=propellant_remaining_after_nominal_kg,
        fuel_margin_kg=fuel_margin_kg,
        fuel_margin_pct=fuel_margin_pct,
        verdict=verdict,
        verdict_reason=verdict_reason,
    )


def solve_kepler_eccentric_anomaly(
    mean_anomaly_rad: float,
    eccentricity: float,
    tol: float = 1e-10,
    max_iter: int = 50,
) -> float:
    """Solve Kepler's equation M = E - e*sin(E) for eccentric anomaly E via Newton-Raphson.

    Kepler's equation is transcendental and has no closed-form inverse for E,
    making it a textbook bridge between Further Maths numerical methods and GNC flight code.
    """
    if not (0.0 <= eccentricity < 1.0):
        raise ValueError("Eccentricity must satisfy 0 <= e < 1 for an elliptical transfer orbit.")

    # Smart initial guess prevents slow convergence for high-eccentricity orbits
    ecc_anom = mean_anomaly_rad if eccentricity < 0.8 else math.pi
    for _ in range(max_iter):
        f_val = ecc_anom - eccentricity * math.sin(ecc_anom) - mean_anomaly_rad
        f_prime = 1.0 - eccentricity * math.cos(ecc_anom)
        delta = f_val / f_prime
        ecc_anom -= delta
        if abs(delta) < tol and abs(f_val) < tol:
            return ecc_anom
    return ecc_anom


def sample_transfer_trajectory(
    mu_m3_s2: float,
    r1_m: float,
    r2_m: float,
    num_points: int = 120,
) -> list[TrajectoryPoint]:
    """Sample points evenly in transfer time along the Hohmann half-ellipse.

    Coordinates are normalized by ``max(r1_m, r2_m)`` with the central body at (0, 0).
    Departure always begins on the +X axis (x > 0, y = 0) and arrival finishes
    on the -X axis (x < 0, y = 0) after sweeping counter-clockwise by pi radians.
    """
    if num_points < 2:
        raise ValueError("num_points must be at least 2.")

    a_m = 0.5 * (r1_m + r2_m)
    e = abs(r2_m - r1_m) / (r1_m + r2_m)
    r_max_m = max(r1_m, r2_m)
    is_raising = r2_m >= r1_m

    points: list[TrajectoryPoint] = []
    for idx in range(num_points):
        frac = idx / (num_points - 1)
        if is_raising:
            # Raising: M goes 0 -> pi (periapsis on +X -> apoapsis on -X)
            mean_anom = frac * math.pi
            ecc_anom = solve_kepler_eccentric_anomaly(mean_anom, e)
            true_anom = 2.0 * math.atan2(
                math.sqrt(1.0 + e) * math.sin(ecc_anom / 2.0),
                math.sqrt(1.0 - e) * math.cos(ecc_anom / 2.0),
            )
            radius_m = a_m * (1.0 - e * math.cos(ecc_anom))
            display_angle = true_anom
        else:
            # Lowering: M goes pi -> 2*pi (apoapsis placed on +X -> periapsis on -X)
            mean_anom = math.pi + frac * math.pi
            ecc_anom = solve_kepler_eccentric_anomaly(mean_anom, e)
            true_anom = 2.0 * math.atan2(
                math.sqrt(1.0 + e) * math.sin(ecc_anom / 2.0),
                math.sqrt(1.0 - e) * math.cos(ecc_anom / 2.0),
            )
            if true_anom < 0.0:
                true_anom += 2.0 * math.pi
            radius_m = a_m * (1.0 - e * math.cos(ecc_anom))
            display_angle = true_anom - math.pi

        speed_m_s = compute_vis_viva_velocity(mu_m3_s2, radius_m, a_m)
        x_norm = (radius_m / r_max_m) * math.cos(display_angle)
        y_norm = (radius_m / r_max_m) * math.sin(display_angle)

        points.append(
            TrajectoryPoint(
                time_fraction=frac,
                mean_anomaly_rad=mean_anom,
                eccentric_anomaly_rad=ecc_anom,
                true_anomaly_rad=true_anom,
                radius_m=radius_m,
                radius_km=radius_m / 1000.0,
                x_norm=x_norm,
                y_norm=y_norm,
                speed_m_s=speed_m_s,
                speed_km_s=speed_m_s / 1000.0,
            )
        )
    return points


def build_math_trace(
    body: CelestialBody,
    h1_km: float,
    h2_km: float,
    kin: HohmannKinematics,
    budget: PropulsionBudget,
) -> list[MathStep]:
    """Build step-by-step substituted equations for the 'Show the Math' drawer."""
    r_body_km = body.radius_m / 1000.0
    t_h_hr = kin.transfer_time_s / 3600.0
    t_h_days = kin.transfer_time_s / 86_400.0
    time_display = (
        f"{t_h_days:.2f} days ({t_h_hr:,.1f} h)"
        if t_h_days >= 2.0
        else f"{t_h_hr:.3f} h ({kin.transfer_time_s:,.0f} s)"
    )

    return [
        MathStep(
            step_id="radii",
            title="1. Orbital Radii (SI Conversion)",
            formula="r₁ = R_body + h₁,   r₂ = R_body + h₂",
            substituted=(
                f"r₁ = {r_body_km:,.1f} km + {h1_km:,.1f} km = {kin.r1_m:,.0f} m  |  "
                f"r₂ = {r_body_km:,.1f} km + {h2_km:,.1f} km = {kin.r2_m:,.0f} m"
            ),
            result=f"r₁ = {kin.r1_m / 1000.0:,.1f} km,  r₂ = {kin.r2_m / 1000.0:,.1f} km",
            function_name="compute_orbital_radius",
            file_path="engine/astrodynamics.py",
            curriculum_ids=["phys_grav_fields"],
        ),
        MathStep(
            step_id="transfer_geometry",
            title="2. Transfer Ellipse Geometry",
            formula="a = (r₁ + r₂) / 2,   e = |r₂ − r₁| / (r₁ + r₂)",
            substituted=(
                f"a = ({kin.r1_m / 1000.0:,.1f} + {kin.r2_m / 1000.0:,.1f}) / 2  |  "
                f"e = |{kin.r2_m / 1000.0:,.1f} − {kin.r1_m / 1000.0:,.1f}| / ({(kin.r1_m + kin.r2_m) / 1000.0:,.1f})"
            ),
            result=f"a = {kin.semi_major_axis_m / 1000.0:,.1f} km,  e = {kin.eccentricity:.4f}",
            function_name="sample_transfer_trajectory",
            file_path="engine/astrodynamics.py",
            curriculum_ids=["fmaths_polar_conics", "fmaths_matrices_frames"],
        ),
        MathStep(
            step_id="circular_velocities",
            title="3. Circular Orbit Velocities",
            formula="v₁ = √(μ / r₁),   v₂ = √(μ / r₂)",
            substituted=(
                f"v₁ = √({body.mu_m3_s2:.6e} / {kin.r1_m:.4e})  |  "
                f"v₂ = √({body.mu_m3_s2:.6e} / {kin.r2_m:.4e})"
            ),
            result=f"v₁ = {kin.v1_m_s / 1000.0:.3f} km/s,  v₂ = {kin.v2_m_s / 1000.0:.3f} km/s",
            function_name="compute_circular_velocity",
            file_path="engine/astrodynamics.py",
            curriculum_ids=["phys_grav_fields"],
        ),
        MathStep(
            step_id="vis_viva",
            title="4. Transfer Ellipse Velocities (Vis-Viva)",
            formula="v_t = √(μ · (2/r − 1/a))",
            substituted=(
                f"v_t1 = √(μ · (2/{kin.r1_m:.4e} − 1/{kin.semi_major_axis_m:.4e}))  |  "
                f"v_t2 = √(μ · (2/{kin.r2_m:.4e} − 1/{kin.semi_major_axis_m:.4e}))"
            ),
            result=f"v_t1 = {kin.vt1_m_s / 1000.0:.3f} km/s,  v_t2 = {kin.vt2_m_s / 1000.0:.3f} km/s",
            function_name="compute_vis_viva_velocity",
            file_path="engine/astrodynamics.py",
            curriculum_ids=["maths_odes_two_body", "fmaths_mechanics_energy"],
        ),
        MathStep(
            step_id="burn_impulses",
            title="5. Tangential Burn Impulses (Δv)",
            formula="Δv₁ = |v_t1 − v₁|,   Δv₂ = |v₂ − v_t2|,   Δv_tot = Δv₁ + Δv₂",
            substituted=(
                f"Δv₁ = |{kin.vt1_m_s:.1f} − {kin.v1_m_s:.1f}| = {kin.delta_v1_m_s:.1f} m/s  |  "
                f"Δv₂ = |{kin.v2_m_s:.1f} − {kin.vt2_m_s:.1f}| = {kin.delta_v2_m_s:.1f} m/s"
            ),
            result=(
                f"Δv₁ = {kin.delta_v1_m_s / 1000.0:.3f} km/s,  "
                f"Δv₂ = {kin.delta_v2_m_s / 1000.0:.3f} km/s,  "
                f"Δv_tot = {kin.delta_v_total_m_s / 1000.0:.3f} km/s"
            ),
            function_name="compute_hohmann_transfer",
            file_path="engine/astrodynamics.py",
            curriculum_ids=["maths_vectors_burn_collinearity"],
        ),
        MathStep(
            step_id="transfer_time",
            title="6. Hohmann Time of Flight (Kepler's Third Law)",
            formula="t_H = π · √(a³ / μ)",
            substituted=f"t_H = π · √(({kin.semi_major_axis_m:.4e})³ / {body.mu_m3_s2:.6e})",
            result=time_display,
            function_name="compute_transfer_time",
            file_path="engine/astrodynamics.py",
            curriculum_ids=["phys_circular_kepler", "fmaths_numerical_kepler", "cs_numerical_methods"],
        ),
        MathStep(
            step_id="exhaust_velocity",
            title="7. Effective Exhaust Velocity & Design Δv",
            formula="v_e = I_sp · g₀,   Δv_design = Δv_tot · (1 + reserve/100)",
            substituted=(
                f"v_e = {budget.isp_s:.1f} s × {G0_M_S2:.5f} m/s² = {budget.exhaust_velocity_m_s:,.1f} m/s  |  "
                f"Δv_design = {kin.delta_v_total_m_s:,.1f} × (1 + {budget.reserve_margin_pct:g}/100)"
            ),
            result=(
                f"v_e = {budget.exhaust_velocity_m_s:,.1f} m/s,  "
                f"Δv_design = {budget.delta_v_design_m_s / 1000.0:.3f} km/s"
            ),
            function_name="compute_tsiolkovsky_budget",
            file_path="engine/astrodynamics.py",
            curriculum_ids=["phys_momentum_thrust"],
        ),
        MathStep(
            step_id="propulsion_budget",
            title="8. Tsiolkovsky Fuel Budget & Verdict",
            formula="m_req = m_dry·(exp(Δv_design / v_e) − 1),   Δv_avail = v_e·ln(m₀ / m_dry)",
            substituted=(
                f"m_req = {budget.dry_mass_kg:,.1f}·(exp({budget.delta_v_design_m_s:,.1f}/{budget.exhaust_velocity_m_s:,.1f}) − 1)  |  "
                f"Δv_avail = {budget.exhaust_velocity_m_s:,.1f}·ln({budget.initial_mass_kg:,.1f}/{budget.dry_mass_kg:,.1f})"
            ),
            result=(
                f"m_req = {budget.required_propellant_kg:,.1f} kg,  "
                f"Δv_avail = {budget.available_delta_v_m_s / 1000.0:.3f} km/s,  "
                f"margin = {budget.fuel_margin_kg:+,.1f} kg ({budget.fuel_margin_pct:+.1f}%) → {budget.verdict}"
            ),
            function_name="compute_tsiolkovsky_budget",
            file_path="engine/astrodynamics.py",
            curriculum_ids=[
                "maths_calculus_tsiolkovsky",
                "maths_exponentials_mass_ratio",
                "cs_state_machines",
                "cs_oop_data_structures",
            ],
        ),
        MathStep(
            step_id="verdict",
            title="9. Feasibility Gate (GO / NO-GO State Transition)",
            formula="verdict = GO  iff  (Δv_avail − Δv_design) ≥ 0",
            substituted=(
                f"Δv_margin = {budget.available_delta_v_m_s / 1000.0:.3f} − "
                f"{budget.delta_v_design_m_s / 1000.0:.3f} = {budget.delta_v_margin_m_s / 1000.0:+.3f} km/s"
            ),
            result=f"Mission Status: {budget.verdict}",
            function_name="run_mission_simulation",
            file_path="engine/astrodynamics.py",
            curriculum_ids=["cs_state_machines", "cs_oop_data_structures"],
        ),
    ]


def run_mission_simulation(request: SimulationRequest) -> SimulationResult:
    """Execute a complete Hohmann transfer and Tsiolkovsky mission simulation.

    Accepts validated display-unit inputs (km, kg, s), converts strictly to SI
    at entry, invokes pure SI astrodynamics routines, and packages display + SI
    values plus trajectory samples and a traceable math derivation.
    """
    body = CENTRAL_BODIES[request.body_id]
    assert request.propellant_mass_kg is not None

    # Convert altitudes strictly from km to SI metres at boundary
    h1_m = request.h1_km * 1000.0
    h2_m = request.h2_km * 1000.0

    kin = compute_hohmann_transfer(body=body, h1_m=h1_m, h2_m=h2_m)
    budget = compute_tsiolkovsky_budget(
        delta_v_nominal_m_s=kin.delta_v_total_m_s,
        dry_mass_kg=request.dry_mass_kg,
        propellant_mass_kg=request.propellant_mass_kg,
        isp_s=request.isp_s,
        reserve_margin_pct=request.reserve_margin_pct,
    )
    trajectory = sample_transfer_trajectory(
        mu_m3_s2=body.mu_m3_s2,
        r1_m=kin.r1_m,
        r2_m=kin.r2_m,
        num_points=120,
    )
    math_trace = build_math_trace(body, request.h1_km, request.h2_km, kin, budget)

    engineering_notes: list[str] = []
    if request.isp_s >= 1500.0:
        engineering_notes.append(
            "Low-thrust note: High-I_sp electric/ion thrusters cannot execute impulsive burns; "
            "real transfers follow a continuous multi-revolution spiral with higher gravity-loss Δv."
        )
    if kin.transfer_direction == "lowering":
        engineering_notes.append(
            "Orbit-lowering transfer: both burns are retrograde (negative signed Δv), "
            "removing orbital energy to drop from the outer circle to the inner circle."
        )
    if body.body_id == "sun":
        engineering_notes.append(
            "Patched-conics simplification: Earth-to-Mars heliocentric transfer treats the planets "
            "as massless points and excludes planetary escape/capture hyperbolas."
        )

    return SimulationResult(
        body_id=body.body_id,
        body_name=body.display_name,
        body_radius_km=body.radius_m / 1000.0,
        mu_m3_s2=body.mu_m3_s2,
        transfer_direction=kin.transfer_direction,
        engine_name=request.engine_name,
        preset_id=request.preset_id,
        h1_km=request.h1_km,
        h2_km=request.h2_km,
        r1_m=kin.r1_m,
        r2_m=kin.r2_m,
        r1_km=kin.r1_m / 1000.0,
        r2_km=kin.r2_m / 1000.0,
        semi_major_axis_m=kin.semi_major_axis_m,
        semi_major_axis_km=kin.semi_major_axis_m / 1000.0,
        eccentricity=kin.eccentricity,
        v1_m_s=kin.v1_m_s,
        vt1_m_s=kin.vt1_m_s,
        vt2_m_s=kin.vt2_m_s,
        v2_m_s=kin.v2_m_s,
        v1_km_s=kin.v1_m_s / 1000.0,
        vt1_km_s=kin.vt1_m_s / 1000.0,
        vt2_km_s=kin.vt2_m_s / 1000.0,
        v2_km_s=kin.v2_m_s / 1000.0,
        delta_v1_m_s=kin.delta_v1_m_s,
        delta_v2_m_s=kin.delta_v2_m_s,
        delta_v_total_m_s=kin.delta_v_total_m_s,
        delta_v1_signed_m_s=kin.delta_v1_signed_m_s,
        delta_v2_signed_m_s=kin.delta_v2_signed_m_s,
        delta_v_design_m_s=budget.delta_v_design_m_s,
        delta_v1_km_s=kin.delta_v1_m_s / 1000.0,
        delta_v2_km_s=kin.delta_v2_m_s / 1000.0,
        delta_v_total_km_s=kin.delta_v_total_m_s / 1000.0,
        delta_v_design_km_s=budget.delta_v_design_m_s / 1000.0,
        transfer_time_s=kin.transfer_time_s,
        transfer_time_hours=kin.transfer_time_s / 3600.0,
        transfer_time_days=kin.transfer_time_s / 86_400.0,
        exhaust_velocity_m_s=budget.exhaust_velocity_m_s,
        initial_mass_kg=budget.initial_mass_kg,
        dry_mass_kg=budget.dry_mass_kg,
        propellant_mass_kg=budget.propellant_mass_kg,
        isp_s=budget.isp_s,
        reserve_margin_pct=budget.reserve_margin_pct,
        required_propellant_nominal_kg=budget.required_propellant_nominal_kg,
        required_propellant_kg=budget.required_propellant_kg,
        propellant_remaining_after_nominal_kg=budget.propellant_remaining_after_nominal_kg,
        available_delta_v_m_s=budget.available_delta_v_m_s,
        available_delta_v_km_s=budget.available_delta_v_m_s / 1000.0,
        delta_v_margin_m_s=budget.delta_v_margin_m_s,
        delta_v_margin_km_s=budget.delta_v_margin_m_s / 1000.0,
        fuel_margin_kg=budget.fuel_margin_kg,
        fuel_margin_pct=budget.fuel_margin_pct,
        verdict=budget.verdict,
        verdict_reason=budget.verdict_reason,
        engineering_notes=engineering_notes,
        trajectory_points=trajectory,
        math_trace=math_trace,
    )
