/**
 * Dual-mode API client for OrbitalPath Explorer.
 *
 * - In "api" mode (local FastAPI server), delegates all requests to /api/*.
 * - In "static" mode (GitHub Pages), runs the exact SI astrodynamics engine,
 *   curriculum filtering, pre-extracted Python source snippets, localStorage
 *   trial persistence, and offline Evidence Synthesizer directly in the browser
 *   with zero /api/* network requests.
 */
(function (global) {
  "use strict";

  const G0_M_S2 = 9.80665;
  const MAX_DV_OVER_VE = 500.0;
  const STORAGE_KEY_TRIALS = "orbitalpath_trials_v1";

  const FORBIDDEN_CLICHES = [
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
  ];

  function isStaticMode() {
    return document.documentElement.dataset.runtime === "static";
  }

  let _bundlePromise = null;

  async function loadBundle() {
    if (!_bundlePromise) {
      _bundlePromise = fetch("./static_bundle.json").then((resp) => {
        if (!resp.ok) throw new Error(`Failed to load static_bundle.json (${resp.status})`);
        return resp.json();
      });
    }
    return _bundlePromise;
  }

  function makeApiError(status, detail) {
    const err = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    err.status = status;
    err.detail = detail;
    return err;
  }

  function formatNumber(n, digits = 1) {
    return Number(n).toLocaleString("en-US", {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    });
  }

  function formatInt(n) {
    return Number(n).toLocaleString("en-US", { maximumFractionDigits: 0 });
  }

  function formatSigned(n, digits = 1) {
    const absStr = formatNumber(Math.abs(n), digits);
    return `${n >= 0 ? "+" : "-"}${absStr}`;
  }

  function formatCompact(n) {
    const num = Number(n);
    return Number.isInteger(num) ? String(num) : String(num);
  }

  function formatTransferTimeShort(hours, days) {
    if (days >= 2.0) {
      return `${days.toFixed(2)} days (${formatNumber(hours, 1)} h)`;
    }
    return `${hours.toFixed(2)} h`;
  }

  function ensurePeriod(text) {
    const stripped = String(text || "").trim();
    if (!stripped) return stripped;
    return [".", "!", "?"].includes(stripped[stripped.length - 1]) ? stripped : `${stripped}.`;
  }

  function withArticle(phrase) {
    const first = String(phrase || "").trim().slice(0, 1).toLowerCase();
    const article = ["a", "e", "i", "o", "u"].includes(first) ? "an" : "a";
    return `${article} ${phrase}`;
  }

  function randomId(prefix) {
    const chars = "0123456789abcdef";
    let out = "";
    for (let i = 0; i < 10; i += 1) {
      out += chars[Math.floor(Math.random() * chars.length)];
    }
    return `${prefix}_${out}`;
  }

  // --- Static SI Astrodynamics Engine (parity with engine/astrodynamics.py) ---

  function validateSimulationRequest(payload) {
    const req = {
      body_id: payload.body_id || "earth",
      h1_km: Number(payload.h1_km),
      h2_km: Number(payload.h2_km),
      dry_mass_kg: Number(payload.dry_mass_kg),
      propellant_mass_kg:
        payload.propellant_mass_kg !== null && payload.propellant_mass_kg !== undefined
          ? Number(payload.propellant_mass_kg)
          : null,
      wet_mass_kg:
        payload.wet_mass_kg !== null && payload.wet_mass_kg !== undefined
          ? Number(payload.wet_mass_kg)
          : null,
      isp_s: Number(payload.isp_s),
      reserve_margin_pct:
        payload.reserve_margin_pct !== undefined ? Number(payload.reserve_margin_pct) : 5.0,
      engine_name: String(payload.engine_name || "Custom").trim() || "Custom",
      preset_id: payload.preset_id || null,
    };

    const finiteFields = [
      req.h1_km,
      req.h2_km,
      req.dry_mass_kg,
      req.propellant_mass_kg,
      req.wet_mass_kg,
      req.isp_s,
      req.reserve_margin_pct,
    ];
    if (finiteFields.some((v) => v !== null && !Number.isFinite(v))) {
      throw makeApiError(422, "Numeric inputs must be finite real numbers (no NaN or Infinity).");
    }
    if (req.reserve_margin_pct < 0 || req.reserve_margin_pct > 100) {
      throw makeApiError(422, "Reserve margin percentage must lie between 0% and 100%.");
    }
    if (req.h1_km <= 0) {
      throw makeApiError(
        422,
        "Initial altitude h₁ must be strictly greater than 0 km above the central body surface (sub-surface or zero-altitude orbits intersect the body)."
      );
    }
    if (req.h2_km <= 0) {
      throw makeApiError(
        422,
        "Target altitude h₂ must be strictly greater than 0 km above the central body surface (sub-surface or zero-altitude orbits intersect the body)."
      );
    }
    if (Math.abs(req.h1_km - req.h2_km) <= 1e-6) {
      throw makeApiError(
        422,
        "Initial and target altitudes are identical (h₁ = h₂); a Hohmann transfer requires two distinct orbital radii."
      );
    }
    if (req.dry_mass_kg <= 0) {
      throw makeApiError(
        422,
        "Spacecraft dry mass (m_dry) must be strictly positive (> 0 kg) because the mass ratio m₀/m_dry divides by m_dry in the Tsiolkovsky equation."
      );
    }
    if (req.isp_s <= 0 || req.isp_s > 50000) {
      throw makeApiError(
        422,
        "Specific impulse (I_sp) must be between 0 (exclusive) and 50,000 s. Typical values range from ~311 s (RP-1/LOX) to ~3,000 s (ion thrusters)."
      );
    }

    if (req.propellant_mass_kg === null && req.wet_mass_kg === null) {
      throw makeApiError(
        422,
        "Provide either propellant_mass_kg (> 0 kg) or wet_mass_kg (> dry_mass_kg) to define the spacecraft propellant load."
      );
    }
    if (req.wet_mass_kg !== null) {
      if (req.wet_mass_kg <= req.dry_mass_kg) {
        throw makeApiError(
          422,
          "Wet mass (m₀) must be strictly greater than dry mass (m_dry) so loaded propellant is positive and ln(m₀/m_dry) > 0 in the Tsiolkovsky rocket equation."
        );
      }
      const inferred = req.wet_mass_kg - req.dry_mass_kg;
      if (req.propellant_mass_kg !== null && Math.abs(inferred - req.propellant_mass_kg) > 1e-3) {
        throw makeApiError(
          422,
          "Inconsistent mass inputs: wet_mass_kg must equal dry_mass_kg + propellant_mass_kg."
        );
      }
      req.propellant_mass_kg = inferred;
    }
    if (req.propellant_mass_kg <= 0) {
      throw makeApiError(
        422,
        "Loaded propellant mass must be strictly positive (> 0 kg) so initial wet mass exceeds dry mass (m₀ > m_dry), required for ln(m₀/m_dry) > 0 in the Tsiolkovsky rocket equation."
      );
    }
    return req;
  }

  function solveKeplerEccentricAnomaly(meanAnomalyRad, eccentricity, tol = 1e-10, maxIter = 50) {
    let eccAnom = eccentricity < 0.8 ? meanAnomalyRad : Math.PI;
    for (let i = 0; i < maxIter; i += 1) {
      const fVal = eccAnom - eccentricity * Math.sin(eccAnom) - meanAnomalyRad;
      const fPrime = 1.0 - eccentricity * Math.cos(eccAnom);
      const delta = fVal / fPrime;
      eccAnom -= delta;
      if (Math.abs(delta) < tol && Math.abs(fVal) < tol) {
        return eccAnom;
      }
    }
    return eccAnom;
  }

  function computeVisViva(mu, r, a) {
    return Math.sqrt(mu * (2.0 / r - 1.0 / a));
  }

  function sampleTransferTrajectory(mu, r1, r2, numPoints = 120) {
    const a = 0.5 * (r1 + r2);
    const e = Math.abs(r2 - r1) / (r1 + r2);
    const rMax = Math.max(r1, r2);
    const isRaising = r2 >= r1;
    const points = [];

    for (let idx = 0; idx < numPoints; idx += 1) {
      const frac = idx / (numPoints - 1);
      let meanAnom;
      let eccAnom;
      let trueAnom;
      let radiusM;
      let displayAngle;

      if (isRaising) {
        meanAnom = frac * Math.PI;
        eccAnom = solveKeplerEccentricAnomaly(meanAnom, e);
        trueAnom =
          2.0 *
          Math.atan2(
            Math.sqrt(1.0 + e) * Math.sin(eccAnom / 2.0),
            Math.sqrt(1.0 - e) * Math.cos(eccAnom / 2.0)
          );
        radiusM = a * (1.0 - e * Math.cos(eccAnom));
        displayAngle = trueAnom;
      } else {
        meanAnom = Math.PI + frac * Math.PI;
        eccAnom = solveKeplerEccentricAnomaly(meanAnom, e);
        trueAnom =
          2.0 *
          Math.atan2(
            Math.sqrt(1.0 + e) * Math.sin(eccAnom / 2.0),
            Math.sqrt(1.0 - e) * Math.cos(eccAnom / 2.0)
          );
        if (trueAnom < 0.0) trueAnom += 2.0 * Math.PI;
        radiusM = a * (1.0 - e * Math.cos(eccAnom));
        displayAngle = trueAnom - Math.PI;
      }

      const speedMS = computeVisViva(mu, radiusM, a);
      points.push({
        time_fraction: frac,
        mean_anomaly_rad: meanAnom,
        eccentric_anomaly_rad: eccAnom,
        true_anomaly_rad: trueAnom,
        radius_m: radiusM,
        radius_km: radiusM / 1000.0,
        x_norm: (radiusM / rMax) * Math.cos(displayAngle),
        y_norm: (radiusM / rMax) * Math.sin(displayAngle),
        speed_m_s: speedMS,
        speed_km_s: speedMS / 1000.0,
      });
    }
    return points;
  }

  function runStaticSimulation(bundle, rawPayload) {
    const req = validateSimulationRequest(rawPayload);
    const body = bundle.presets.central_bodies[req.body_id];
    if (!body) {
      throw makeApiError(422, `Unsupported central body '${req.body_id}'.`);
    }

    const r1 = body.radius_m + req.h1_km * 1000.0;
    const r2 = body.radius_m + req.h2_km * 1000.0;
    const a = 0.5 * (r1 + r2);
    const e = Math.abs(r2 - r1) / (r1 + r2);
    const direction = r2 > r1 ? "raising" : "lowering";

    const v1 = Math.sqrt(body.mu_m3_s2 / r1);
    const v2 = Math.sqrt(body.mu_m3_s2 / r2);
    const vt1 = computeVisViva(body.mu_m3_s2, r1, a);
    const vt2 = computeVisViva(body.mu_m3_s2, r2, a);

    const dv1Signed = vt1 - v1;
    const dv2Signed = v2 - vt2;
    const dv1 = Math.abs(dv1Signed);
    const dv2 = Math.abs(dv2Signed);
    const dvTot = dv1 + dv2;
    const transferTimeS = Math.PI * Math.sqrt((a ** 3) / body.mu_m3_s2);
    const transferTimeH = transferTimeS / 3600.0;
    const transferTimeD = transferTimeS / 86400.0;

    const ve = req.isp_s * G0_M_S2;
    const dvDesign = dvTot * (1.0 + req.reserve_margin_pct / 100.0);
    const ratioDesign = dvDesign / ve;
    if (ratioDesign > MAX_DV_OVER_VE) {
      throw makeApiError(
        422,
        `Required Δv/v_e ratio (${ratioDesign.toFixed(1)}) exceeds single-stage physical limits (max ${MAX_DV_OVER_VE.toFixed(0)}). Increase I_sp or use multi-stage staging.`
      );
    }

    const m0 = req.dry_mass_kg + req.propellant_mass_kg;
    const dvAvail = ve * Math.log(m0 / req.dry_mass_kg);
    const dvMargin = dvAvail - dvDesign;
    const reqPropNom = req.dry_mass_kg * (Math.exp(dvTot / ve) - 1.0);
    const reqProp = req.dry_mass_kg * (Math.exp(ratioDesign) - 1.0);
    const propRemNom = m0 * Math.exp(-dvTot / ve) - req.dry_mass_kg;
    const fuelMarginKg = req.propellant_mass_kg - reqProp;
    const fuelMarginPct = (fuelMarginKg / reqProp) * 100.0;
    const isGo = dvMargin >= -1e-9;
    const verdict = isGo ? "GO" : "NO-GO";

    const verdictReason = isGo
      ? `Available Δv (${(dvAvail / 1000.0).toFixed(3)} km/s) meets or exceeds design Δv (${(dvDesign / 1000.0).toFixed(3)} km/s) including ${formatCompact(req.reserve_margin_pct)}% reserve, leaving ${formatSigned(fuelMarginKg, 1)} kg (${formatSigned(fuelMarginPct, 1)}%) fuel margin.`
      : `Propellant shortfall of ${formatNumber(Math.abs(fuelMarginKg), 1)} kg (${fuelMarginPct.toFixed(1)}%): available Δv (${(dvAvail / 1000.0).toFixed(3)} km/s) is below design Δv (${(dvDesign / 1000.0).toFixed(3)} km/s). Increase I_sp, load more propellant, or reduce dry mass.`;

    const engineeringNotes = [];
    if (req.isp_s >= 1500.0) {
      engineeringNotes.push(
        "Low-thrust note: High-I_sp electric/ion thrusters cannot execute impulsive burns; real transfers follow a continuous multi-revolution spiral with higher gravity-loss Δv."
      );
    }
    if (direction === "lowering") {
      engineeringNotes.push(
        "Orbit-lowering transfer: both burns are retrograde (negative signed Δv), removing orbital energy to drop from the outer circle to the inner circle."
      );
    }
    if (body.body_id === "sun") {
      engineeringNotes.push(
        "Patched-conics simplification: Earth-to-Mars heliocentric transfer treats the planets as massless points and excludes planetary escape/capture hyperbolas."
      );
    }

    const rBodyKm = body.radius_m / 1000.0;
    const timeDisplay =
      transferTimeD >= 2.0
        ? `${transferTimeD.toFixed(2)} days (${formatNumber(transferTimeH, 1)} h)`
        : `${transferTimeH.toFixed(3)} h (${formatInt(transferTimeS)} s)`;

    const mathTrace = [
      {
        step_id: "radii",
        title: "1. Orbital Radii (SI Conversion)",
        formula: "r₁ = R_body + h₁,   r₂ = R_body + h₂",
        substituted: `r₁ = ${formatNumber(rBodyKm, 1)} km + ${formatNumber(req.h1_km, 1)} km = ${formatInt(r1)} m  |  r₂ = ${formatNumber(rBodyKm, 1)} km + ${formatNumber(req.h2_km, 1)} km = ${formatInt(r2)} m`,
        result: `r₁ = ${formatNumber(r1 / 1000.0, 1)} km,  r₂ = ${formatNumber(r2 / 1000.0, 1)} km`,
        function_name: "compute_orbital_radius",
        file_path: "engine/astrodynamics.py",
        curriculum_ids: ["phys_grav_fields"],
      },
      {
        step_id: "transfer_geometry",
        title: "2. Transfer Ellipse Geometry",
        formula: "a = (r₁ + r₂) / 2,   e = |r₂ − r₁| / (r₁ + r₂)",
        substituted: `a = (${formatNumber(r1 / 1000.0, 1)} + ${formatNumber(r2 / 1000.0, 1)}) / 2  |  e = |${formatNumber(r2 / 1000.0, 1)} − ${formatNumber(r1 / 1000.0, 1)}| / (${formatNumber((r1 + r2) / 1000.0, 1)})`,
        result: `a = ${formatNumber(a / 1000.0, 1)} km,  e = ${e.toFixed(4)}`,
        function_name: "sample_transfer_trajectory",
        file_path: "engine/astrodynamics.py",
        curriculum_ids: ["fmaths_polar_conics", "fmaths_matrices_frames"],
      },
      {
        step_id: "circular_velocities",
        title: "3. Circular Orbit Velocities",
        formula: "v₁ = √(μ / r₁),   v₂ = √(μ / r₂)",
        substituted: `v₁ = √(${body.mu_m3_s2.toExponential(6)} / ${r1.toExponential(4)})  |  v₂ = √(${body.mu_m3_s2.toExponential(6)} / ${r2.toExponential(4)})`,
        result: `v₁ = ${(v1 / 1000.0).toFixed(3)} km/s,  v₂ = ${(v2 / 1000.0).toFixed(3)} km/s`,
        function_name: "compute_circular_velocity",
        file_path: "engine/astrodynamics.py",
        curriculum_ids: ["phys_grav_fields"],
      },
      {
        step_id: "vis_viva",
        title: "4. Transfer Ellipse Velocities (Vis-Viva)",
        formula: "v_t = √(μ · (2/r − 1/a))",
        substituted: `v_t1 = √(μ · (2/${r1.toExponential(4)} − 1/${a.toExponential(4)}))  |  v_t2 = √(μ · (2/${r2.toExponential(4)} − 1/${a.toExponential(4)}))`,
        result: `v_t1 = ${(vt1 / 1000.0).toFixed(3)} km/s,  v_t2 = ${(vt2 / 1000.0).toFixed(3)} km/s`,
        function_name: "compute_vis_viva_velocity",
        file_path: "engine/astrodynamics.py",
        curriculum_ids: ["maths_odes_two_body", "fmaths_mechanics_energy"],
      },
      {
        step_id: "burn_impulses",
        title: "5. Tangential Burn Impulses (Δv)",
        formula: "Δv₁ = |v_t1 − v₁|,   Δv₂ = |v₂ − v_t2|,   Δv_tot = Δv₁ + Δv₂",
        substituted: `Δv₁ = |${vt1.toFixed(1)} − ${v1.toFixed(1)}| = ${dv1.toFixed(1)} m/s  |  Δv₂ = |${v2.toFixed(1)} − ${vt2.toFixed(1)}| = ${dv2.toFixed(1)} m/s`,
        result: `Δv₁ = ${(dv1 / 1000.0).toFixed(3)} km/s,  Δv₂ = ${(dv2 / 1000.0).toFixed(3)} km/s,  Δv_tot = ${(dvTot / 1000.0).toFixed(3)} km/s`,
        function_name: "compute_hohmann_transfer",
        file_path: "engine/astrodynamics.py",
        curriculum_ids: ["maths_vectors_burn_collinearity"],
      },
      {
        step_id: "transfer_time",
        title: "6. Hohmann Time of Flight (Kepler's Third Law)",
        formula: "t_H = π · √(a³ / μ)",
        substituted: `t_H = π · √((${a.toExponential(4)})³ / ${body.mu_m3_s2.toExponential(6)})`,
        result: timeDisplay,
        function_name: "compute_transfer_time",
        file_path: "engine/astrodynamics.py",
        curriculum_ids: ["phys_circular_kepler", "fmaths_numerical_kepler", "cs_numerical_methods"],
      },
      {
        step_id: "exhaust_velocity",
        title: "7. Effective Exhaust Velocity & Design Δv",
        formula: "v_e = I_sp · g₀,   Δv_design = Δv_tot · (1 + reserve/100)",
        substituted: `v_e = ${req.isp_s.toFixed(1)} s × ${G0_M_S2.toFixed(5)} m/s² = ${formatNumber(ve, 1)} m/s  |  Δv_design = ${formatNumber(dvTot, 1)} × (1 + ${formatCompact(req.reserve_margin_pct)}/100)`,
        result: `v_e = ${formatNumber(ve, 1)} m/s,  Δv_design = ${(dvDesign / 1000.0).toFixed(3)} km/s`,
        function_name: "compute_tsiolkovsky_budget",
        file_path: "engine/astrodynamics.py",
        curriculum_ids: ["phys_momentum_thrust"],
      },
      {
        step_id: "propulsion_budget",
        title: "8. Tsiolkovsky Fuel Budget & Verdict",
        formula: "m_req = m_dry·(exp(Δv_design / v_e) − 1),   Δv_avail = v_e·ln(m₀ / m_dry)",
        substituted: `m_req = ${formatNumber(req.dry_mass_kg, 1)}·(exp(${formatNumber(dvDesign, 1)}/${formatNumber(ve, 1)}) − 1)  |  Δv_avail = ${formatNumber(ve, 1)}·ln(${formatNumber(m0, 1)}/${formatNumber(req.dry_mass_kg, 1)})`,
        result: `m_req = ${formatNumber(reqProp, 1)} kg,  Δv_avail = ${(dvAvail / 1000.0).toFixed(3)} km/s,  margin = ${formatSigned(fuelMarginKg, 1)} kg (${formatSigned(fuelMarginPct, 1)}%) → ${verdict}`,
        function_name: "compute_tsiolkovsky_budget",
        file_path: "engine/astrodynamics.py",
        curriculum_ids: [
          "maths_calculus_tsiolkovsky",
          "maths_exponentials_mass_ratio",
          "cs_state_machines",
          "cs_oop_data_structures",
        ],
      },
      {
        step_id: "verdict",
        title: "9. Feasibility Gate (GO / NO-GO State Transition)",
        formula: "verdict = GO  iff  (Δv_avail − Δv_design) ≥ 0",
        substituted: `Δv_margin = ${(dvAvail / 1000.0).toFixed(3)} − ${(dvDesign / 1000.0).toFixed(3)} = ${formatSigned(dvMargin / 1000.0, 3)} km/s`,
        result: `Mission Status: ${verdict}`,
        function_name: "run_mission_simulation",
        file_path: "engine/astrodynamics.py",
        curriculum_ids: ["cs_state_machines", "cs_oop_data_structures"],
      },
    ];

    return {
      request: req,
      result: {
        body_id: body.body_id,
        body_name: body.display_name,
        body_radius_km: rBodyKm,
        mu_m3_s2: body.mu_m3_s2,
        transfer_direction: direction,
        engine_name: req.engine_name,
        preset_id: req.preset_id,
        h1_km: req.h1_km,
        h2_km: req.h2_km,
        r1_m: r1,
        r2_m: r2,
        r1_km: r1 / 1000.0,
        r2_km: r2 / 1000.0,
        semi_major_axis_m: a,
        semi_major_axis_km: a / 1000.0,
        eccentricity: e,
        v1_m_s: v1,
        vt1_m_s: vt1,
        vt2_m_s: vt2,
        v2_m_s: v2,
        v1_km_s: v1 / 1000.0,
        vt1_km_s: vt1 / 1000.0,
        vt2_km_s: vt2 / 1000.0,
        v2_km_s: v2 / 1000.0,
        delta_v1_m_s: dv1,
        delta_v2_m_s: dv2,
        delta_v_total_m_s: dvTot,
        delta_v1_signed_m_s: dv1Signed,
        delta_v2_signed_m_s: dv2Signed,
        delta_v_design_m_s: dvDesign,
        delta_v1_km_s: dv1 / 1000.0,
        delta_v2_km_s: dv2 / 1000.0,
        delta_v_total_km_s: dvTot / 1000.0,
        delta_v_design_km_s: dvDesign / 1000.0,
        transfer_time_s: transferTimeS,
        transfer_time_hours: transferTimeH,
        transfer_time_days: transferTimeD,
        exhaust_velocity_m_s: ve,
        initial_mass_kg: m0,
        dry_mass_kg: req.dry_mass_kg,
        propellant_mass_kg: req.propellant_mass_kg,
        isp_s: req.isp_s,
        reserve_margin_pct: req.reserve_margin_pct,
        required_propellant_nominal_kg: reqPropNom,
        required_propellant_kg: reqProp,
        propellant_remaining_after_nominal_kg: propRemNom,
        available_delta_v_m_s: dvAvail,
        available_delta_v_km_s: dvAvail / 1000.0,
        delta_v_margin_m_s: dvMargin,
        delta_v_margin_km_s: dvMargin / 1000.0,
        fuel_margin_kg: fuelMarginKg,
        fuel_margin_pct: fuelMarginPct,
        verdict,
        verdict_reason: verdictReason,
        engineering_notes: engineeringNotes,
        trajectory_points: sampleTransferTrajectory(body.mu_m3_s2, r1, r2, 120),
        math_trace: mathTrace,
      },
    };
  }

  // --- Static localStorage TrialStore ---

  function readStoredTrials() {
    try {
      const raw = global.localStorage.getItem(STORAGE_KEY_TRIALS);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  }

  function writeStoredTrials(trials) {
    try {
      global.localStorage.setItem(STORAGE_KEY_TRIALS, JSON.stringify(trials));
    } catch {
      // Ignore storage quota errors gracefully
    }
  }

  // --- Static Offline Evidence Synthesizer (parity with engine/evidence.py) ---

  function runStaticEvidenceSynthesis(trials, payload) {
    const mode = payload.mode === "sop" ? "sop" : "ucas";
    const hypRaw = String(payload.hypothesis_tested || "").trim();
    const tradeRaw = String(payload.key_tradeoff_observed || "").trim();
    const conceptRaw = String(payload.alevel_concept_applied || "").trim();
    if (hypRaw.length < 5 || tradeRaw.length < 5 || conceptRaw.length < 3) {
      throw makeApiError(422, "Please complete all 3 Guided Reflection inputs before synthesizing.");
    }
    if (!trials.length) {
      throw makeApiError(422, "At least one logged simulation trial is required to synthesize evidence.");
    }

    const joined = `${hypRaw} ${tradeRaw} ${conceptRaw}`.toLowerCase();
    const clicheWarnings = [];
    for (const phrase of FORBIDDEN_CLICHES) {
      if (joined.includes(phrase)) {
        clicheWarnings.push(
          `Detected cliché phrase '${phrase}' in your reflection note. Consider replacing it with a specific physical quantity, hypothesis, or design constraint.`
        );
      }
    }

    const first = trials[0].result;
    const last = trials[trials.length - 1].result;
    const hypothesis = ensurePeriod(hypRaw);
    const tradeoff = ensurePeriod(tradeRaw);
    const syllabus = ensurePeriod(conceptRaw);
    const firstTime = formatTransferTimeShort(first.transfer_time_hours, first.transfer_time_days);
    const lastTime = formatTransferTimeShort(last.transfer_time_hours, last.transfer_time_days);

    let context;
    let quantitative;
    let engineeringTradeoff;
    let syllabusLink;

    if (trials.length === 1) {
      if (mode === "ucas") {
        context = `To verify theoretical two-body orbital mechanics in code, I built a Python Hohmann transfer model and tested ${withArticle(first.body_name)} transfer from ${formatInt(first.h1_km)} km to ${formatInt(first.h2_km)} km altitude. Hypothesis: ${hypothesis}`;
        quantitative = `Using vis-viva calculations in SI units, the mission required Δv₁ = ${first.delta_v1_km_s.toFixed(3)} km/s and Δv₂ = ${first.delta_v2_km_s.toFixed(3)} km/s (Δv_total = ${first.delta_v_total_km_s.toFixed(3)} km/s; Δv_design = ${first.delta_v_design_km_s.toFixed(3)} km/s with ${formatCompact(first.reserve_margin_pct)}% reserve) over t_H = ${firstTime}. With ${first.engine_name} (I_sp = ${formatCompact(first.isp_s)} s, m_dry = ${formatInt(first.dry_mass_kg)} kg, m_prop = ${formatInt(first.propellant_mass_kg)} kg), the Tsiolkovsky equation yielded ${formatNumber(first.required_propellant_kg, 1)} kg required propellant and a ${formatSigned(first.fuel_margin_kg, 1)} kg (${formatSigned(first.fuel_margin_pct, 1)}%) margin (${first.verdict}).`;
        engineeringTradeoff = `The key constraint was propellant efficiency relative to the ${first.available_delta_v_km_s.toFixed(3)} km/s available Δv budget. ${tradeoff}`;
        syllabusLink = `This connected my A-Level study of ${syllabus.replace(/\.$/, "")} directly to university-level orbital mechanics, propulsion sizing, and test-verified numerical software.`;
      } else {
        context = `As an independent computational engineering investigation, I developed OrbitalPath Explorer in Python (FastAPI, Pydantic v2, HTML5 Canvas) to evaluate coplanar two-impulse Hohmann transfers under strict SI invariants. Focusing on ${withArticle(first.body_name)} transfer from ${formatInt(first.h1_km)} km to ${formatInt(first.h2_km)} km altitude, I framed a testable design hypothesis: ${hypothesis}`;
        quantitative = `The vis-viva energy integral produced circular speeds of ${first.v1_km_s.toFixed(3)} km/s and ${first.v2_km_s.toFixed(3)} km/s with transfer-ellipse endpoints of ${first.vt1_km_s.toFixed(3)} km/s and ${first.vt2_km_s.toFixed(3)} km/s, requiring impulsive burns of Δv₁ = ${first.delta_v1_km_s.toFixed(3)} km/s and Δv₂ = ${first.delta_v2_km_s.toFixed(3)} km/s (Δv_total = ${first.delta_v_total_km_s.toFixed(3)} km/s) across a Keplerian transit of t_H = ${firstTime}. Applying a ${formatCompact(first.reserve_margin_pct)}% reserve raised the design target to ${first.delta_v_design_km_s.toFixed(3)} km/s. Evaluating ${first.engine_name} (I_sp = ${formatCompact(first.isp_s)} s, v_e = ${formatNumber(first.exhaust_velocity_m_s, 1)} m/s) with ${formatInt(first.dry_mass_kg)} kg dry mass and ${formatInt(first.propellant_mass_kg)} kg loaded propellant gave an available Δv of ${first.available_delta_v_km_s.toFixed(3)} km/s versus ${formatNumber(first.required_propellant_kg, 1)} kg required propellant, producing a ${formatSigned(first.fuel_margin_kg, 1)} kg (${formatSigned(first.fuel_margin_pct, 1)}%) fuel margin and a ${first.verdict} launch-feasibility state.`;
        engineeringTradeoff = `Inspecting the exponential sensitivity of the rocket equation exposed the primary system trade-off. ${tradeoff} Automated unit checks verified that boundary inputs and unit conversions remained fail-closed throughout the simulation.`;
        syllabusLink = `Through this build I bridged ${syllabus.replace(/\.$/, "")} with core astronautical engineering methods—specifically two-body dynamics, propulsion mass-fraction budgeting, and reproducible state persistence—providing a quantitative foundation for degree-level aerospace systems design.`;
      }
    } else {
      const n = trials.length;
      const dReq = last.required_propellant_kg - first.required_propellant_kg;
      const dMargin = last.fuel_margin_kg - first.fuel_margin_kg;
      const dIsp = last.isp_s - first.isp_s;
      const midNote =
        n === 3
          ? ` An intermediate configuration (${trials[1].result.engine_name}, I_sp = ${formatCompact(trials[1].result.isp_s)} s, Δv_total = ${trials[1].result.delta_v_total_km_s.toFixed(3)} km/s) required ${formatNumber(trials[1].result.required_propellant_kg, 1)} kg propellant and closed at ${formatSigned(trials[1].result.fuel_margin_kg, 1)} kg (${trials[1].result.verdict}).`
          : "";

      if (mode === "ucas") {
        context = `Using a Python Hohmann transfer simulator I built and unit-tested in SI units, I ran ${n} controlled iterations on ${withArticle(first.body_name)} mission (${formatInt(first.h1_km)}→${formatInt(first.h2_km)} km). Hypothesis: ${hypothesis}`;
        quantitative = `Iteration 1 (${first.engine_name}, I_sp = ${formatCompact(first.isp_s)} s, Δv_total = ${first.delta_v_total_km_s.toFixed(3)} km/s, t_H = ${firstTime}) needed ${formatNumber(first.required_propellant_kg, 1)} kg propellant against ${formatInt(first.propellant_mass_kg)} kg loaded, ending ${first.verdict} (${formatSigned(first.fuel_margin_kg, 1)} kg, ${formatSigned(first.fuel_margin_pct, 1)}%).${midNote} Iteration ${n} (${last.engine_name}, I_sp = ${formatCompact(last.isp_s)} s, Δv_total = ${last.delta_v_total_km_s.toFixed(3)} km/s, t_H = ${lastTime}) changed required propellant by ${formatSigned(dReq, 1)} kg to ${formatNumber(last.required_propellant_kg, 1)} kg, shifting fuel margin by ${formatSigned(dMargin, 1)} kg to ${formatSigned(last.fuel_margin_kg, 1)} kg (${formatSigned(last.fuel_margin_pct, 1)}%, ${last.verdict}).`;
        engineeringTradeoff = `Comparing ΔI_sp = ${dIsp >= 0 ? "+" : ""}${formatCompact(dIsp)} s highlighted the nonlinear mass penalty of chemical propulsion: ${tradeoff}`;
        syllabusLink = `Applying ${syllabus.replace(/\.$/, "")} directly linked A-Level theory to quantitative spacecraft propulsion trade studies and defensible GO/NO-GO engineering gating.`;
      } else {
        context = `To study how mission parameters drive launch feasibility rather than stopping at textbook formulas, I engineered OrbitalPath Explorer and logged ${n} reproducible simulation trials starting from ${withArticle(first.body_name)} transfer between ${formatInt(first.h1_km)} km and ${formatInt(first.h2_km)} km altitude. Each trial persisted complete SI kinematics, propellant assumptions, and reserve margins in SQLite to test a clear hypothesis: ${hypothesis}`;
        quantitative = `In the baseline run (Trial 1: '${trials[0].label}'), the ${first.engine_name} engine (I_sp = ${formatCompact(first.isp_s)} s, v_e = ${formatNumber(first.exhaust_velocity_m_s, 1)} m/s) had to deliver Δv_total = ${first.delta_v_total_km_s.toFixed(3)} km/s (Δv_design = ${first.delta_v_design_km_s.toFixed(3)} km/s with ${formatCompact(first.reserve_margin_pct)}% reserve) across a t_H = ${firstTime} transfer. With ${formatInt(first.dry_mass_kg)} kg dry mass and ${formatInt(first.propellant_mass_kg)} kg loaded propellant, Tsiolkovsky sizing demanded ${formatNumber(first.required_propellant_kg, 1)} kg, producing a fuel margin of ${formatSigned(first.fuel_margin_kg, 1)} kg (${formatSigned(first.fuel_margin_pct, 1)}%) and a ${first.verdict} verdict.${midNote} By Trial ${n} ('${trials[n - 1].label}', ${last.engine_name}, I_sp = ${formatCompact(last.isp_s)} s, Δv_total = ${last.delta_v_total_km_s.toFixed(3)} km/s, t_H = ${lastTime}), required propellant moved by ${formatSigned(dReq, 1)} kg to ${formatNumber(last.required_propellant_kg, 1)} kg while available Δv reached ${last.available_delta_v_km_s.toFixed(3)} km/s, moving the margin by ${formatSigned(dMargin, 1)} kg to ${formatSigned(last.fuel_margin_kg, 1)} kg (${formatSigned(last.fuel_margin_pct, 1)}%) and terminating at ${last.verdict}.`;
        engineeringTradeoff = `Across this ${first.verdict} → ${last.verdict} progression (ΔI_sp = ${dIsp >= 0 ? "+" : ""}${formatCompact(dIsp)} s), the exponential term exp(Δv / v_e) governed whether dry mass and propellant volume remained practical. ${tradeoff} Documenting exact deltas prevented qualitative guesswork and mirrored real preliminary mission design reviews.`;
        syllabusLink = `These iterations translated ${syllabus.replace(/\.$/, "")} into working astrodynamics software verified by automated pytest benchmarks. Combining analytical derivations with fail-closed validation and reproducible experiment logs reflects the exact quantitative discipline I aim to develop in a university Astronautical Engineering degree.`;
      }
    }

    const heading =
      mode === "ucas"
        ? "UCAS Personal Statement Evidence Block"
        : "Statement of Purpose Project Narrative";
    const mdLines = [
      `# OrbitalPath Explorer — ${heading}`,
      "",
      "## 1. Context",
      context,
      "",
      "## 2. Quantitative Experiment",
      quantitative,
      "",
      "## 3. Engineering Trade-off",
      engineeringTradeoff,
      "",
      "## 4. Syllabus Link",
      syllabusLink,
      "",
      "## Appendix: Logged Trial Telemetry",
      "",
      "| # | Trial | Body | Orbit (km) | Engine (I_sp) | Δv_tot (km/s) | t_H | m_req (kg) | Margin (kg / %) | Verdict |",
      "|---|---|---|---|---|---|---|---|---|---|",
    ];
    trials.forEach((t, idx) => {
      const r = t.result;
      const tStr = formatTransferTimeShort(r.transfer_time_hours, r.transfer_time_days);
      mdLines.push(
        `| ${idx + 1} | ${t.label} | ${r.body_name} | ${formatInt(r.h1_km)}→${formatInt(r.h2_km)} | ${r.engine_name} (${formatCompact(r.isp_s)} s) | ${r.delta_v_total_km_s.toFixed(3)} | ${tStr} | ${formatNumber(r.required_propellant_kg, 1)} | ${formatSigned(r.fuel_margin_kg, 1)} (${formatSigned(r.fuel_margin_pct, 1)}%) | **${r.verdict}** |`
      );
    });
    const markdown = `${mdLines.join("\n")}\n`;
    const prose = `${context} ${quantitative} ${engineeringTradeoff} ${syllabusLink}`;

    const comparisonSummary = trials.map((t, idx) => {
      const r = t.result;
      return {
        index: idx + 1,
        id: t.id,
        label: t.label,
        body: r.body_name,
        h1_km: Number(r.h1_km.toFixed(1)),
        h2_km: Number(r.h2_km.toFixed(1)),
        engine: r.engine_name,
        isp_s: Number(r.isp_s.toFixed(1)),
        delta_v_total_km_s: Number(r.delta_v_total_km_s.toFixed(3)),
        delta_v_design_km_s: Number(r.delta_v_design_km_s.toFixed(3)),
        available_delta_v_km_s: Number(r.available_delta_v_km_s.toFixed(3)),
        transfer_time_hours: Number(r.transfer_time_hours.toFixed(2)),
        transfer_time_days: Number(r.transfer_time_days.toFixed(2)),
        dry_mass_kg: Number(r.dry_mass_kg.toFixed(1)),
        propellant_mass_kg: Number(r.propellant_mass_kg.toFixed(1)),
        required_propellant_kg: Number(r.required_propellant_kg.toFixed(1)),
        fuel_margin_kg: Number(r.fuel_margin_kg.toFixed(1)),
        fuel_margin_pct: Number(r.fuel_margin_pct.toFixed(1)),
        verdict: r.verdict,
      };
    });

    return {
      id: randomId("ev"),
      mode,
      created_at: new Date().toISOString(),
      trial_ids: trials.map((t) => t.id),
      sections: {
        context,
        quantitative_experiment: quantitative,
        engineering_tradeoff: engineeringTradeoff,
        syllabus_link: syllabusLink,
      },
      markdown,
      word_count: prose.trim().split(/\s+/).length,
      char_count: prose.length,
      cliche_warnings: clicheWarnings,
      comparison_summary: comparisonSummary,
    };
  }

  // --- Shared Helper for API mode ---

  async function apiJson(url, options) {
    const resp = await fetch(url, options);
    const data = await resp.json();
    if (!resp.ok) {
      const msg = Array.isArray(data.detail)
        ? data.detail.map((d) => String(d.msg || "").replace(/^Value error,\s*/i, "")).join(" ")
        : data.detail || `Request failed (${resp.status}).`;
      throw makeApiError(resp.status, msg);
    }
    return data;
  }

  // --- Public Dual-Mode Interface ---

  const OrbitalAPI = {
    isStaticMode,

    async getPresets() {
      if (isStaticMode()) {
        const bundle = await loadBundle();
        return bundle.presets;
      }
      return apiJson("/api/presets");
    },

    async getCurriculum({ include_further_maths = true, subject = "all", module = "all", search = "" } = {}) {
      if (isStaticMode()) {
        const bundle = await loadBundle();
        const items = bundle.curriculum || [];
        const q = String(search || "").trim().toLowerCase();
        const filtered = items.filter((card) => {
          if (!include_further_maths && card.is_further_maths) return false;
          if (subject && subject.toLowerCase() !== "all" && card.alevel_subject.toLowerCase() !== subject.toLowerCase()) {
            return false;
          }
          if (module && module.toLowerCase() !== "all" && card.university_module.toLowerCase() !== module.toLowerCase()) {
            return false;
          }
          if (q) {
            const hay = [
              card.alevel_subject,
              card.alevel_topic,
              card.alevel_concept,
              card.university_module,
              card.university_detail,
              card.formula_display,
              card.code_target ? card.code_target.function : "",
            ]
              .join(" ")
              .toLowerCase();
            if (!hay.includes(q)) return false;
          }
          return true;
        });
        return {
          total: items.length,
          count: filtered.length,
          include_further_maths,
          items: filtered,
        };
      }

      const params = new URLSearchParams({ include_further_maths: String(include_further_maths) });
      if (subject && subject !== "all") params.set("subject", subject);
      if (module && module !== "all") params.set("module", module);
      if (search && search.trim()) params.set("search", search.trim());
      return apiJson(`/api/curriculum?${params.toString()}`);
    },

    async getCodeSnippet(functionName) {
      if (isStaticMode()) {
        const bundle = await loadBundle();
        const snippet = bundle.code_snippets && bundle.code_snippets[functionName];
        if (!snippet) {
          throw makeApiError(404, `Unknown or non-exposed code symbol '${functionName}'.`);
        }
        return snippet;
      }
      return apiJson(`/api/code-snippet/${encodeURIComponent(functionName)}`);
    },

    async simulate(payload) {
      if (isStaticMode()) {
        const bundle = await loadBundle();
        return runStaticSimulation(bundle, payload).result;
      }
      return apiJson("/api/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    },

    async listTrials() {
      if (isStaticMode()) {
        return readStoredTrials();
      }
      return apiJson("/api/trials");
    },

    async createTrial({ simulation, label = null }) {
      if (isStaticMode()) {
        const bundle = await loadBundle();
        const { request, result } = runStaticSimulation(bundle, simulation);
        const cleanLabel =
          label && String(label).trim()
            ? String(label).trim()
            : `${result.body_name} ${request.h1_km}→${request.h2_km} km (${result.engine_name})`;
        const record = {
          id: randomId("tr"),
          created_at: new Date().toISOString(),
          label: cleanLabel,
          preset_id: request.preset_id,
          body_id: request.body_id,
          engine_name: request.engine_name,
          request,
          result,
        };
        const trials = readStoredTrials();
        trials.unshift(record);
        writeStoredTrials(trials);
        return record;
      }
      return apiJson("/api/trials", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ simulation, label }),
      });
    },

    async deleteTrial(trialId) {
      if (isStaticMode()) {
        const trials = readStoredTrials();
        const next = trials.filter((t) => t.id !== trialId);
        writeStoredTrials(next);
        return { deleted: next.length !== trials.length, id: trialId };
      }
      return apiJson(`/api/trials/${encodeURIComponent(trialId)}`, { method: "DELETE" });
    },

    async synthesizeEvidence(payload) {
      if (isStaticMode()) {
        const all = readStoredTrials();
        const byId = new Map(all.map((t) => [t.id, t]));
        const uniqueIds = Array.from(new Set(payload.trial_ids || []));
        const selected = uniqueIds.map((id) => byId.get(id)).filter(Boolean);
        if (selected.length !== uniqueIds.length) {
          throw makeApiError(404, "One or more selected trials could not be found in local storage.");
        }
        return runStaticEvidenceSynthesis(selected, payload);
      }
      return apiJson("/api/evidence/synthesize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    },

    async exportEvidence(payload) {
      const format = payload.export_format === "json" ? "json" : "markdown";
      const ext = format === "json" ? "json" : "md";
      const mode = payload.mode === "sop" ? "sop" : "ucas";
      const filename = `orbitalpath-evidence-${mode}.${ext}`;

      if (isStaticMode()) {
        const all = readStoredTrials();
        const byId = new Map(all.map((t) => [t.id, t]));
        const uniqueIds = Array.from(new Set(payload.trial_ids || []));
        const selected = uniqueIds.map((id) => byId.get(id)).filter(Boolean);
        if (selected.length !== uniqueIds.length) {
          throw makeApiError(404, "One or more selected trials could not be found in local storage.");
        }
        const evidence = runStaticEvidenceSynthesis(selected, payload);
        if (format === "json") {
          const obj = {
            evidence,
            reflection: {
              hypothesis_tested: payload.hypothesis_tested,
              key_tradeoff_observed: payload.key_tradeoff_observed,
              alevel_concept_applied: payload.alevel_concept_applied,
            },
            trials: selected.map((t) => {
              const { trajectory_points, math_trace, ...compactResult } = t.result;
              return {
                id: t.id,
                label: t.label,
                created_at: t.created_at,
                request: t.request,
                result: compactResult,
              };
            }),
          };
          return {
            blob: new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" }),
            filename,
          };
        }
        return {
          blob: new Blob([evidence.markdown], { type: "text/markdown; charset=utf-8" }),
          filename,
        };
      }

      const resp = await fetch("/api/evidence/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!resp.ok) {
        throw makeApiError(resp.status, `Export failed (${resp.status}).`);
      }
      return { blob: await resp.blob(), filename };
    },
  };

  global.OrbitalAPI = OrbitalAPI;
})(window);
